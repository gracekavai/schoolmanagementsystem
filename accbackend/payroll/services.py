from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from django.db.models import Sum
from myapp.models import JournalEntry, JournalLine, AccountingPeriod, SystemAccountMapping
from .models import PayrollRun


def refresh_payroll_totals(payroll):
    payslips = list(payroll.payslips.all())
    gross = sum((payslip.gross_salary for payslip in payslips), Decimal('0.00'))
    deductions = sum((payslip.total_deductions for payslip in payslips), Decimal('0.00'))
    net = sum((payslip.net_salary for payslip in payslips), Decimal('0.00'))
    payroll.total_gross = gross
    payroll.total_deductions = deductions
    payroll.total_net = net
    payroll.save(update_fields=('total_gross', 'total_deductions', 'total_net'))

@transaction.atomic
def post_payroll_to_gl(payroll_id, posted_by):
    payroll = PayrollRun.objects.get(pk=payroll_id)
    if payroll.status == 'PAID':
        raise ValueError("Payroll is already paid and posted.")

    # 1. Calculate totals
    totals = payroll.payslips.aggregate(
        gross=Sum('basic_salary') + Sum('allowances'),
        paye=Sum('paye'),
        nssf=Sum('nssf'),
        shif=Sum('shif'),
        levy=Sum('housing_levy'),
        other=Sum('other_deductions'),
        net=Sum('net_salary')
    )
    
    total_gross = totals['gross'] or Decimal('0.00')
    total_net = totals['net'] or Decimal('0.00')
    total_deductions = total_gross - total_net

    if total_gross == 0:
        raise ValueError("Payroll has no values.")

    payroll.total_gross = total_gross
    payroll.total_deductions = total_deductions
    payroll.total_net = total_net

    # 2. Setup Accounting Period
    period = AccountingPeriod.objects.filter(start_date__lte=timezone.localdate(), end_date__gte=timezone.localdate(), status='OPEN').first()
    if not period:
        raise ValueError("No open accounting period for today.")

    # 3. Create Journal Entry
    entry = JournalEntry.objects.create(
        entry_number=f"PAY-{payroll.id}",
        entry_date=timezone.localdate(),
        period=period,
        financial_year=payroll.financial_year,
        status='POSTED',
        source_type='MANUAL',
        memo=f"Payroll for {payroll.period_name}",
        posted_at=timezone.now(),
        posted_by=posted_by
    )

    # 4. Post the Lines (Dr Salaries, Cr Net Pay, Cr Deductions)
    # Note: You must map these keys in your SystemAccountMapping
    salary_exp = SystemAccountMapping.objects.get(key='SALARY_EXPENSE').account
    net_pay_liab = SystemAccountMapping.objects.get(key='NET_PAY_LIABILITY').account
    statutory_liab = SystemAccountMapping.objects.get(key='STATUTORY_DEDUCTIONS').account

    JournalLine.objects.create(journal_entry=entry, account=salary_exp, debit=total_gross, description="Gross Salary Expense")
    JournalLine.objects.create(journal_entry=entry, account=net_pay_liab, credit=total_net, description="Net Pay Owed to Staff")
    JournalLine.objects.create(journal_entry=entry, account=statutory_liab, credit=total_deductions, description="PAYE, NSSF, SHIF, Levy")

    payroll.status = 'PAID'
    payroll.journal_entry = entry
    payroll.save()

    return entry