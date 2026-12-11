from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from myapp.models import JournalEntry, JournalLine, ChartOfAccount, SystemAccountMapping, AccountingPeriod
from .models import PurchaseOrder, GoodsReceivedNote, StockIssue

def _get_period(date):
    period = AccountingPeriod.objects.filter(start_date__lte=date, end_date__gte=date, status='OPEN').first()
    if not period:
        raise ValueError(f"No open accounting period for {date}.")
    return period

def _get_system_account(key):
    try:
        return SystemAccountMapping.objects.get(key=key).account
    except SystemAccountMapping.DoesNotExist:
        raise ValueError(f"System Account '{key}' not configured. Add it in Django Admin.")

@transaction.atomic
def post_goods_received(grn_id, posted_by):
    grn = GoodsReceivedNote.objects.get(pk=grn_id)
    po = grn.purchase_order
    
    if po.status == 'RECEIVED':
        raise ValueError("This Purchase Order has already been received.")

    # 1. Calculate total inventory value
    total_value = sum((line.line_total for line in po.lines.all()), Decimal('0.00'))
    if total_value <= 0:
        raise ValueError("PO has no value.")

    # 2. Setup Accounting
    period = _get_period(grn.received_date)
    inventory_acc = _get_system_account('INVENTORY_ASSET') # e.g., 1300 Inventory
    ap_acc = _get_system_account('ACCOUNTS_PAYABLE') # e.g., 2300 Accounts Payable

    # 3. Create Journal Entry
    entry = JournalEntry.objects.create(
        entry_number=f"GRN-{grn.grn_number}",
        entry_date=grn.received_date,
        period=period,
        financial_year=period.financial_year,
        status='POSTED',
        source_type='PURCHASE',
        memo=f"Received goods for PO {po.order_number}",
        posted_at=timezone.now(),
        posted_by=posted_by
    )

    JournalLine.objects.create(journal_entry=entry, account=inventory_acc, debit=total_value, description="Stock Received")
    JournalLine.objects.create(journal_entry=entry, account=ap_acc, credit=total_value, description="Owed to Supplier")

    # 4. Update PO status
    po.status = 'RECEIVED'
    po.save()

    return entry

@transaction.atomic
def post_stock_issue(issue_id, posted_by):
    issue = StockIssue.objects.get(pk=issue_id)
    
    # For simplicity, we use a standard cost per issue (e.g. 100 KSh) if not tracked precisely.
    # In a real system, you'd calculate the weighted average cost of the item.
    # We will assume KSh 100 per unit for now to get the GL working.
    UNIT_COST = Decimal('100.00') 
    total_value = issue.quantity * UNIT_COST

    period = _get_period(issue.issue_date)
    expense_acc = _get_system_account('SUPPLIES_EXPENSE') # e.g., 5600 Supplies Expense
    inventory_acc = _get_system_account('INVENTORY_ASSET')

    entry = JournalEntry.objects.create(
        entry_number=f"ISS-{issue.issue_number}",
        entry_date=issue.issue_date,
        period=period,
        financial_year=period.financial_year,
        status='POSTED',
        source_type='MANUAL',
        memo=f"Issued {issue.quantity} {issue.item.name} to {issue.department}",
        posted_at=timezone.now(),
        posted_by=posted_by
    )

    JournalLine.objects.create(journal_entry=entry, account=expense_acc, debit=total_value, description=f"{issue.department} Expense")
    JournalLine.objects.create(journal_entry=entry, account=inventory_acc, credit=total_value, description="Reduction in Stock")

    return entry