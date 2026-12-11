# ============================================================
# UMOJA SENIOR SCHOOL — Bulk opening balances loader
# ============================================================
# Reads a CSV of (admission_number, opening_balance), sets each
# student's opening_balance, and posts the opening journal to the GL.
#
# Idempotent: if a student's opening journal is already posted,
# their row is skipped. Re-running does not double-post.
#
# Usage:
#   python manage.py load_opening_balances --csv opening_balances.csv --dry-run
#   python manage.py load_opening_balances --csv opening_balances.csv --confirm
# ============================================================

import csv
from decimal import Decimal, InvalidOperation

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from myapp import services
from myapp.models import FinancialYear, JournalEntry, Student


ZERO = Decimal('0.00')


class Command(BaseCommand):
    help = (
        'Load opening balances from a CSV and post the opening journals '
        'to the GL. Idempotent and dry-run by default.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--csv', type=str, required=True,
            help='Path to the CSV file.',
        )
        parser.add_argument(
            '--year', type=str, default=None,
            help='Financial year name (defaults to the active year).',
        )
        parser.add_argument(
            '--dry-run', action='store_true',
            help='Parse and validate but do not modify anything.',
        )
        parser.add_argument(
            '--confirm', action='store_true',
            help='Required to actually write changes.',
        )
        parser.add_argument(
            '--posted-by', type=str, default='system',
            help='Username recorded on the opening journals.',
        )

    def handle(self, *args, **options):
        csv_path = options['csv']
        year_name = options['year']
        dry_run = options['dry_run']
        confirm = options['confirm']
        posted_by = options['posted_by']

        if not dry_run and not confirm:
            raise CommandError(
                'Refusing to run without --dry-run or --confirm. '
                'Run with --dry-run first.'
            )

        # ---- Load the financial year ----
        if year_name:
            try:
                fy = FinancialYear.objects.get(name=year_name)
            except FinancialYear.DoesNotExist:
                raise CommandError(f'FinancialYear "{year_name}" not found.')
        else:
            fy = FinancialYear.objects.filter(is_active=True).first()
            if not fy:
                raise CommandError(
                    'No active financial year. Pass --year FYxxxx, or '
                    'mark one as active in admin.'
                )

        if fy.is_closed:
            raise CommandError(f'{fy.name} is closed.')

        # ---- Parse the CSV ----
        try:
            rows = self._parse_csv(csv_path)
        except (OSError, csv.Error) as exc:
            raise CommandError(f'Cannot read CSV: {exc}')

        if not rows:
            raise CommandError('CSV is empty (no data rows).')

        # ---- Validate all rows before writing anything ----
        seen = set()
        problems = []
        total_positive = ZERO
        total_negative = ZERO
        for i, (adm, val) in enumerate(rows, start=2):  # start=2 to match Excel row numbers
            if adm in seen:
                problems.append(f'Row {i}: duplicate admission_number {adm}')
                continue
            seen.add(adm)
            try:
                Student.objects.get(admission_number=adm)
            except Student.DoesNotExist:
                problems.append(f'Row {i}: student {adm} not found')
                continue
            if val > ZERO:
                total_positive += val
            elif val < ZERO:
                total_negative += val

        if problems:
            self.stdout.write(self.style.ERROR('CSV has validation errors:'))
            for p in problems:
                self.stdout.write(f'  {p}')
            raise CommandError(f'{len(problems)} problem(s) — nothing written.')

        net = total_positive + total_negative
        self.stdout.write(f'CSV path: {csv_path}')
        self.stdout.write(f'Financial year: {fy.name}')
        self.stdout.write(f'Rows in CSV: {len(rows)}')
        self.stdout.write(f'Sum of positive balances (debits): {total_positive}')
        self.stdout.write(f'Sum of negative balances (credits): {total_negative}')
        self.stdout.write(f'Net receivables: {net}')
        self.stdout.write('')

        if dry_run:
            self.stdout.write(self.style.WARNING(
                'DRY RUN — nothing written, no journal posted.'
            ))
            self.stdout.write('Sample rows (first 10):')
            for adm, val in rows[:10]:
                self.stdout.write(f'  {adm:<15} {val:>14}')
            if len(rows) > 10:
                self.stdout.write(f'  … and {len(rows) - 10} more.')
            return

        # ---- Apply, atomically ----
        applied_count = 0
        already_posted = 0
        try:
            with transaction.atomic():
                for adm, val in rows:
                    student = Student.objects.select_for_update().get(
                        admission_number=adm
                    )
                    # Skip if an opening journal already exists for this
                    # student in this year.
                    already = JournalEntry.objects.filter(
                        source_type='OPENING_BALANCE',
                        external_reference=f'OPENING:{student.pk}:{fy.pk}',
                    ).exists()
                    if already:
                        already_posted += 1
                        continue
                    student.opening_balance = val
                    student.save(update_fields=['opening_balance'])
                    applied_count += 1

                # Post the opening journals — the service is idempotent
                # and will skip students already posted.
                posted = services.post_student_opening_balances(
                    financial_year_id=fy.pk, posted_by=posted_by,
                )
        except Exception as exc:
            raise CommandError(f'Load failed: {exc}')

        self.stdout.write(self.style.SUCCESS(
            f'\nUpdated opening_balance on {applied_count} student(s).'
        ))
        self.stdout.write(self.style.SUCCESS(
            f'Posted opening journal for {posted} student(s).'
        ))
        if already_posted:
            self.stdout.write(
                f'Skipped {already_posted} student(s) — already posted.'
            )
        self.stdout.write('')
        self.stdout.write(
            'Verify Trial Balance still balances: '
            'GET /api/reports/trial-balance/'
        )

    def _parse_csv(self, path):
        rows = []
        with open(path, 'r', encoding='utf-8-sig', newline='') as f:
            # utf-8-sig strips a UTF-8 BOM if Excel added one — common on Windows
            reader = csv.DictReader(f)
            required = {'admission_number', 'opening_balance'}
            if not reader.fieldnames or not required.issubset(
                {h.strip() for h in reader.fieldnames if h}
            ):
                raise CommandError(
                    f'CSV must have columns: {sorted(required)}. '
                    f'Got: {reader.fieldnames}'
                )
            for row in reader:
                adm = (row.get('admission_number') or '').strip()
                raw_val = (row.get('opening_balance') or '').strip()
                if not adm:
                    continue  # skip blank rows
                try:
                    val = Decimal(raw_val)
                except (InvalidOperation, TypeError):
                    raise CommandError(
                        f'Row with admission {adm}: '
                        f'opening_balance "{raw_val}" is not a valid number.'
                    )
                # Round to 2dp to avoid MySQL decimal truncation surprises
                val = val.quantize(Decimal('0.01'))
                rows.append((adm, val))
        return rows