from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from myapp.models import JournalEntry, JournalLine, AccountingPeriod, SystemAccountMapping
from .models import ImprestAdvance, ExpenseReceipt

def _get_period(date):
    period = AccountingPeriod.objects.filter(start_date__lte=date, end_date__gte=date, status='OPEN').first()
    if not period:
        raise ValueError(f"No open accounting period for {date}.")
    return period

def _get_system_account(key):
    try:
        return SystemAccountMapping.objects.get(key=key).account
    except SystemAccountMapping.DoesNotExist:
        raise ValueError(f"System Account '{key}' not configured.")

@transaction.atomic
def issue_advance(advance_id, posted_by):
    advance = ImprestAdvance.objects.get(pk=advance_id)
    if advance.status != 'OPEN':
        raise ValueError("Advance is not open.")

    period = _get_period(advance.issue_date)
    imprest_acc = _get_system_account('STAFF_IMPREST') # e.g., 1200 Staff Imprest
    bank_acc = _get_system_account('BANK') # e.g., 1020 Bank

    entry = JournalEntry.objects.create(
        entry_number=f"IMP-{advance.pk}",
        entry_date=advance.issue_date,
        period=period,
        financial_year=period.financial_year,
        status='POSTED',
        source_type='MANUAL',
        memo=f"Advance to {advance.staff_name} for {advance.activity.name}",
        posted_at=timezone.now(),
        posted_by=posted_by
    )

    JournalLine.objects.create(journal_entry=entry, account=imprest_acc, debit=advance.amount, description="Imprest Issued")
    JournalLine.objects.create(journal_entry=entry, account=bank_acc, credit=advance.amount, description="Funds withdrawn")

    advance.journal_entry = entry
    advance.save()
    return entry

@transaction.atomic
def settle_advance(advance_id, posted_by):
    advance = ImprestAdvance.objects.get(pk=advance_id)
    if advance.status != 'OPEN':
        raise ValueError("Advance is already settled.")

    total_spent = sum(r.amount for r in advance.receipts.all())
    if total_spent > advance.amount:
        raise ValueError("Total receipts exceed the advance amount.")
    
    returned_cash = advance.amount - total_spent

    period = _get_period(timezone.localdate())
    imprest_acc = _get_system_account('STAFF_IMPREST')
    expense_acc = _get_system_account('ACTIVITY_EXPENSE') # e.g., 5700 Activity Expenses
    bank_acc = _get_system_account('BANK')

    entry = JournalEntry.objects.create(
        entry_number=f"SET-{advance.pk}",
        entry_date=timezone.localdate(),
        period=period,
        financial_year=period.financial_year,
        status='POSTED',
        source_type='MANUAL',
        memo=f"Settlement of advance for {advance.activity.name}",
        posted_at=timezone.now(),
        posted_by=posted_by
    )

    # 1. Convert receipts to expenses
    if total_spent > 0:
        JournalLine.objects.create(journal_entry=entry, account=expense_acc, debit=total_spent, description="Activity Expenses")
    
    # 2. Return unspent cash to bank
    if returned_cash > 0:
        JournalLine.objects.create(journal_entry=entry, account=bank_acc, debit=returned_cash, description="Unspent funds returned")

    # 3. Clear the full advance from the staff member
    JournalLine.objects.create(journal_entry=entry, account=imprest_acc, credit=advance.amount, description="Imprest Cleared")

    advance.status = 'SETTLED'
    advance.save()
    return entry