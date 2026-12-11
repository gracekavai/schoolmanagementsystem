# ============================================================
# UMOJA SENIOR SCHOOL — Financial year close
# ============================================================
# Posts a single journal that zeroes all Income and Expense
# accounts and moves the net result to Retained Earnings.
# Marks the year as is_closed=True.
#
# Usage:
#   python manage.py close_financial_year --year FY2026 --dry-run
#   python manage.py close_financial_year --year FY2026
#
# Safety features:
#  - Dry run by default unless you explicitly pass no flag? No — we
#    require either --dry-run OR --confirm. No default posting.
#  - Refuses if the year is already closed.
#  - Refuses if any period in the year is still OPEN — you must close
#    periods first so no late entries sneak in.
#  - Refuses if P&L total is zero (nothing to close; likely a mistake).
#  - The whole operation is atomic: either the journal posts and the
#    year locks, or nothing changes.
# ============================================================

from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Sum
from django.db.models.functions import Coalesce
from django.utils import timezone

from myapp import services
from myapp.models import (
    AccountingPeriod,
    ChartOfAccount,
    FinancialYear,
    JournalEntry,
    JournalLine,
    SystemAccountMapping,
)


ZERO = Decimal('0.00')


class Command(BaseCommand):
    help = (
        'Close a financial year: post the retained-earnings journal, '
        'zero all income and expense accounts, and lock the year.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--year', type=str, required=True,
            help='Financial year name (e.g. FY2026).',
        )
        parser.add_argument(
            '--dry-run', action='store_true',
            help='Show the journal that would be posted. Do not post.',
        )
        parser.add_argument(
            '--confirm', action='store_true',
            help='Required to actually post. Without this, nothing changes.',
        )
        parser.add_argument(
            '--posted-by', type=str, default='system',
            help='Username to record on the closing journal.',
        )

    def handle(self, *args, **options):
        year_name = options['year']
        dry_run = options['dry_run']
        confirm = options['confirm']
        posted_by = options['posted_by']

        if not dry_run and not confirm:
            raise CommandError(
                'Refusing to run without --dry-run or --confirm. '
                'Run with --dry-run first to see the journal.'
            )

        # ---- Load the year ----
        try:
            fy = FinancialYear.objects.get(name=year_name)
        except FinancialYear.DoesNotExist:
            raise CommandError(f'FinancialYear "{year_name}" not found.')

        if fy.is_closed:
            raise CommandError(
                f'{fy.name} is already closed. '
                f'Reopen it in admin before re-running.'
            )

        # ---- Refuse if any period is still open ----
        open_periods = AccountingPeriod.objects.filter(
            financial_year=fy, status='OPEN',
        ).order_by('start_date')
        if open_periods.exists():
            names = ', '.join(open_periods.values_list('name', flat=True))
            raise CommandError(
                f'The following periods are still OPEN: {names}. '
                f'Close them all before closing the year.'
            )

        # ---- Find the retained earnings account ----
        try:
            retained_mapping = SystemAccountMapping.objects.select_related(
                'account',
            ).get(key='RETAINED_EARNINGS')
        except SystemAccountMapping.DoesNotExist:
            raise CommandError(
                'SystemAccountMapping for RETAINED_EARNINGS is missing. '
                'Create it in admin (key=RETAINED_EARNINGS, account=3100).'
            )
        retained = retained_mapping.account

        # ---- Identify a closing period and date ----
        last_period = AccountingPeriod.objects.filter(
            financial_year=fy,
        ).order_by('-end_date').first()
        if not last_period:
            raise CommandError(f'{fy.name} has no accounting periods.')
        close_date = last_period.end_date

        # ---- Compute per-account P&L balances ----
        lines = (
            JournalLine.objects
            .filter(
                journal_entry__financial_year=fy,
                journal_entry__status__in=('POSTED', 'REVERSED'),
                account__account_type__in=('INCOME', 'EXPENSE'),
            )
            .values('account_id',
                    'account__account_code',
                    'account__account_name',
                    'account__account_type')
            .annotate(
                dr=Coalesce(Sum('debit'), ZERO),
                cr=Coalesce(Sum('credit'), ZERO),
            )
            .order_by('account__account_code')
        )

        closing_lines = []   # tuples (account, debit, credit, note)
        total_income = ZERO  # credit - debit for income accounts
        total_expense = ZERO # debit - credit for expense accounts

        for row in lines:
            if row['account__account_type'] == 'INCOME':
                balance = row['cr'] - row['dr']      # normal credit
                if balance > ZERO:
                    closing_lines.append((
                        row['account_id'],
                        balance,           # debit income to zero it
                        ZERO,
                        f'Close income {row["account__account_code"]}',
                    ))
                    total_income += balance
                elif balance < ZERO:
                    # Abnormal: income account has a debit balance
                    closing_lines.append((
                        row['account_id'],
                        ZERO,
                        -balance,
                        f'Close income {row["account__account_code"]}',
                    ))
                    total_income += balance
            else:  # EXPENSE
                balance = row['dr'] - row['cr']      # normal debit
                if balance > ZERO:
                    closing_lines.append((
                        row['account_id'],
                        ZERO,
                        balance,           # credit expense to zero it
                        f'Close expense {row["account__account_code"]}',
                    ))
                    total_expense += balance
                elif balance < ZERO:
                    # Abnormal: expense has a credit balance (refund)
                    closing_lines.append((
                        row['account_id'],
                        -balance,
                        ZERO,
                        f'Close expense {row["account__account_code"]}',
                    ))
                    total_expense += balance

        net_profit = total_income - total_expense

        if not closing_lines:
            raise CommandError(
                f'{fy.name} has no income or expense activity. '
                f'Nothing to close.'
            )

        # Add the balancing line to Retained Earnings
        if net_profit > ZERO:
            closing_lines.append((
                retained.pk, ZERO, net_profit,
                f'Net profit for {fy.name}',
            ))
        elif net_profit < ZERO:
            closing_lines.append((
                retained.pk, -net_profit, ZERO,
                f'Net loss for {fy.name}',
            ))
        else:
            # Should never happen given closing_lines is non-empty,
            # but guard anyway.
            raise CommandError(
                f'{fy.name}: net income = net expense; closing would be '
                f'a zero journal. Investigate before closing.'
            )

        # ---- Report ----
        self.stdout.write(
            f'Year {fy.name} ({fy.start_date} .. {fy.end_date})'
        )
        self.stdout.write(f'Closing date: {close_date}')
        self.stdout.write(f'Retained Earnings account: {retained.account_code} {retained.account_name}')
        self.stdout.write('')
        self.stdout.write('Proposed closing journal:')
        for acct_id, dr, cr, note in closing_lines:
            acct = ChartOfAccount.objects.get(pk=acct_id)
            dr_s = f'Dr {dr:>12}' if dr > ZERO else ' ' * 15
            cr_s = f'Cr {cr:>12}' if cr > ZERO else ' ' * 15
            self.stdout.write(
                f'  {acct.account_code:<6} {acct.account_name:<28} '
                f'{dr_s}  {cr_s}  {note}'
            )
        self.stdout.write('')
        self.stdout.write(
            f'Total income:    {total_income:>14}'
        )
        self.stdout.write(
            f'Total expense:   {total_expense:>14}'
        )
        self.stdout.write(
            f'Net profit:      {net_profit:>14}'
        )

        if dry_run:
            self.stdout.write(self.style.WARNING(
                '\nDRY RUN — nothing posted, year NOT closed.'
            ))
            return

        # ---- Post the closing journal ----
        try:
            with transaction.atomic():
                # Re-check inside the transaction
                fy_locked = FinancialYear.objects.select_for_update().get(pk=fy.pk)
                if fy_locked.is_closed:
                    raise CommandError(
                        f'{fy.name} was closed by another process.'
                    )

                # Use the last period (all periods are CLOSED at this point,
                # but we need an existing period reference for the journal).
                # The service _get_period_for_date would reject a closed
                # period, so we build the journal directly here.
                entry = JournalEntry.objects.create(
                    entry_number=self._next_entry_number(),
                    entry_date=close_date,
                    period=last_period,
                    financial_year=fy_locked,
                    status='DRAFT',
                    source_type='YEAR_CLOSE',
                    memo=f'Year close {fy.name}',
                    external_reference=f'YEAR_CLOSE:{fy.pk}',
                    posted_by=posted_by,
                )
                for acct_id, dr, cr, note in closing_lines:
                    JournalLine.objects.create(
                        journal_entry=entry,
                        account_id=acct_id,
                        debit=dr,
                        credit=cr,
                        description=note,
                    )
                # Validate balance
                totals = entry.lines.aggregate(
                    d=Coalesce(Sum('debit'), ZERO),
                    c=Coalesce(Sum('credit'), ZERO),
                )
                if totals['d'] != totals['c']:
                    raise CommandError(
                        f'Closing journal is unbalanced: '
                        f'Dr {totals["d"]} vs Cr {totals["c"]}. '
                        f'Nothing was posted.'
                    )
                entry.status = 'POSTED'
                entry.posted_at = timezone.now()
                entry.posted_by = posted_by or 'system'
                entry.save(update_fields=[
                    'status', 'posted_at', 'posted_by', 'updated_at',
                ])

                # Lock the year
                fy_locked.is_closed = True
                fy_locked.save(update_fields=['is_closed', 'updated_at'])
        except Exception as exc:
            raise CommandError(f'Year close failed: {exc}')

        self.stdout.write(self.style.SUCCESS(
            f'\nPosted closing journal {entry.entry_number} '
            f'dated {close_date}.'
        ))
        self.stdout.write(self.style.SUCCESS(
            f'{fy.name} is now CLOSED. No further postings accepted.'
        ))
        self.stdout.write(
            'Reminder: also mark the next year as is_active=True in admin, '
            'and create its accounting periods before any new transactions.'
        )

    def _next_entry_number(self):
        from myapp.models import JournalEntry
        last = (
            JournalEntry.objects.select_for_update().order_by('-id')
            .values_list('entry_number', flat=True).first()
        )
        if not last:
            return 'JE-000001'
        try:
            n = int(last.split('-')[-1])
        except (ValueError, IndexError):
            n = JournalEntry.objects.count()
        return f'JE-{n + 1:06d}'