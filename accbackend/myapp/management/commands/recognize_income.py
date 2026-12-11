# ============================================================
# UMOJA SENIOR SCHOOL — Fee income recognition command
# ============================================================
# Moves Deferred Fee Income into Fee Income on a schedule.
#
# Usage examples:
#   python manage.py recognize_income --through 2026-04-30
#       Recognize all charges with charge_date <= 2026-04-30
#       that have not yet been recognized.
#
#   python manage.py recognize_income --through 2026-04-30 --dry-run
#       Show what would be recognized; do not post.
#
#   python manage.py recognize_income --term 1 --year 2026
#       Recognize all charges in Term 1 of 2026 (Jan–Apr).
#
#   python manage.py recognize_income --term 1 --year 2026 --recognition-date 2026-04-30
#       Same, but posts the journal on the term-end date.
#
# Design notes:
#  - Recognition journals are dated on the term end date (or the date
#    passed via --recognition-date), NOT today. That places the
#    recognition in the correct accounting period.
#  - The command is idempotent: charges already recognized (recognized_date
#    is not null) are skipped.
#  - All work is inside a single atomic block per recognition date. If
#    posting fails, no partial recognition is left in the books.
# ============================================================

from datetime import date, datetime

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from myapp import services
from myapp.models import (
    AccountingPeriod,
    FeeCharge,
    FinancialYear,
)


# Term definitions for Kenyan senior schools. Adjust to match yours.
# Each term is (start_month, start_day, end_month, end_day).
TERMS = {
    '1': (1, 1, 4, 30),
    '2': (5, 1, 8, 31),
    '3': (9, 1, 11, 30),
}


class Command(BaseCommand):
    help = (
        'Recognize deferred fee income. Moves Deferred Fee Income to '
        'Fee Income for charges up to a given date or term.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--through', type=str, default=None,
            help='Recognize charges with charge_date <= YYYY-MM-DD.',
        )
        parser.add_argument(
            '--term', type=str, default=None,
            help='Term number (1, 2, or 3). Requires --year.',
        )
        parser.add_argument(
            '--year', type=int, default=None,
            help='Academic year, used with --term.',
        )
        parser.add_argument(
            '--recognition-date', type=str, default=None,
            help=(
                'Date to post the recognition journal. '
                'Defaults to term end date or --through date.'
            ),
        )
        parser.add_argument(
            '--dry-run', action='store_true',
            help='Show what would be recognized; do not post.',
        )
        parser.add_argument(
            '--posted-by', type=str, default='system',
            help='Username to record on the journal.',
        )

    def handle(self, *args, **options):
        through = options['through']
        term = options['term']
        year = options['year']
        rec_date_str = options['recognition_date']
        dry_run = options['dry_run']
        posted_by = options['posted_by']

        # ---- Resolve the date range to recognize ----
        if term:
            if not year:
                raise CommandError('--term requires --year.')
            if term not in TERMS:
                raise CommandError(f'Term must be one of {list(TERMS)}.')
            sm, sd, em, ed = TERMS[term]
            start = date(year, sm, sd)
            end = date(year, em, ed)
        elif through:
            try:
                end = datetime.strptime(through, '%Y-%m-%d').date()
            except ValueError:
                raise CommandError('--through must be YYYY-MM-DD.')
            start = None
        else:
            raise CommandError('Supply --through YYYY-MM-DD or --term N --year YYYY.')

        # ---- Resolve the recognition journal date ----
        if rec_date_str:
            try:
                recognition_date = datetime.strptime(rec_date_str, '%Y-%m-%d').date()
            except ValueError:
                raise CommandError('--recognition-date must be YYYY-MM-DD.')
        else:
            recognition_date = end

        # ---- Verify an open period exists for the recognition date ----
        period = AccountingPeriod.objects.filter(
            start_date__lte=recognition_date,
            end_date__gte=recognition_date,
            status='OPEN',
        ).first()
        if not period:
            raise CommandError(
                f'No OPEN accounting period covers {recognition_date}. '
                f'Create one, or pass --recognition-date inside an open period.'
            )
        if period.financial_year.is_closed:
            raise CommandError(
                f'Financial year {period.financial_year.name} is CLOSED.'
            )

        # ---- Find eligible charges ----
        qs = FeeCharge.objects.filter(
            posting_status='POSTED',
            recognized_date__isnull=True,
            charge_date__lte=end,
        )
        if start is not None:
            qs = qs.filter(charge_date__gte=start)

        charges = list(qs.order_by('charge_date', 'id'))

        if not charges:
            self.stdout.write(self.style.WARNING(
                f'No unrecognized POSTED charges found for '
                f'{start or "beginning"} .. {end}. Nothing to do.'
            ))
            return

    
        # Compute total in Decimal to avoid float issues
        from decimal import Decimal
        total = sum((c.amount for c in charges), Decimal('0.00'))

        self.stdout.write(
            f'Found {len(charges)} charge(s) totalling KSh {total}.'
        )
        self.stdout.write(
            f'Recognition journal will be dated {recognition_date} '
            f'into period "{period.name}".'
        )

        if dry_run:
            self.stdout.write(self.style.WARNING('DRY RUN — no journal posted.'))
            for c in charges[:20]:
                self.stdout.write(
                    f'  {c.pk}: {c.student.admission_number} '
                    f'{c.charge_date} KSh {c.amount} — {c.description}'
                )
            if len(charges) > 20:
                self.stdout.write(f'  … and {len(charges) - 20} more.')
            return

        # ---- Post the recognition journal ----
        try:
            with transaction.atomic():
                entry = services.recognize_fee_income(
                    charge_ids=[c.pk for c in charges],
                    recognition_date=recognition_date,
                    posted_by=posted_by,
                )
        except Exception as exc:
            raise CommandError(f'Recognition failed: {exc}')

        self.stdout.write(self.style.SUCCESS(
            f'Posted recognition journal {entry.entry_number} '
            f'for KSh {total} dated {recognition_date}.'
        ))
        self.stdout.write(
            f'{len(charges)} charge(s) marked recognized.'
        )