# ============================================================
# UMOJA SENIOR SCHOOL — ACCOUNTING REPORTS
# ============================================================
# All reports derive from JournalLine filtered by POSTED or REVERSED.
# DRAFT entries are never included.
# A reversed entry's lines remain in the ledger, so they are included
# alongside their mirror reversal — the net effect is zero.
# ============================================================

from datetime import date
from decimal import Decimal

from django.db.models import Sum, Q, F
from django.db.models.functions import Coalesce

from .models import (
    ChartOfAccount,
    FeeCharge,
    FeePayment,
    JournalEntry,
    JournalLine,
    Student,
)


ZERO = Decimal('0.00')

# Statuses that contribute to balances. Reversed entries still exist in
# the ledger; their effect is cancelled by the reversal entry, not by
# removing them from history.
LIVE_STATUSES = ('POSTED', 'REVERSED')


# ------------------------------------------------------------
# Internal helpers
# ------------------------------------------------------------

def _lines_qs(start=None, end=None, account_ids=None):
    """Base queryset of journal lines within a date range, live statuses only."""
    qs = JournalLine.objects.filter(
        journal_entry__status__in=LIVE_STATUSES,
    )
    if start is not None:
        qs = qs.filter(journal_entry__entry_date__gte=start)
    if end is not None:
        qs = qs.filter(journal_entry__entry_date__lte=end)
    if account_ids is not None:
        qs = qs.filter(account_id__in=account_ids)
    return qs


def _signed_amount(account_type, debit, credit):
    """
    Convert a debit/credit pair to a single signed figure in the account's
    normal-balance direction.

    Asset / Expense: Dr increases, Cr decreases →  signed = debit - credit
    Liability / Equity / Income: Cr increases, Dr decreases →  signed = credit - debit
    """
    if account_type in ('ASSET', 'EXPENSE'):
        return debit - credit
    return credit - debit


# ------------------------------------------------------------
# 1. General Ledger (per-account transaction history)
# ------------------------------------------------------------

def general_ledger(*, account_id, start=None, end=None):
    """
    Return running-balance transaction list for one account.

    Each row: {date, entry_number, memo, source_type, debit, credit, balance}
    """
    account = ChartOfAccount.objects.get(pk=account_id)

    # Opening balance = net of all live lines BEFORE the start date
    opening = ZERO
    if start is not None:
        pre = _lines_qs(account_ids=[account_id], end=start - _one_day())
        agg = pre.aggregate(
            d=Coalesce(Sum('debit'), ZERO),
            c=Coalesce(Sum('credit'), ZERO),
        )
        opening = _signed_amount(account.account_type, agg['d'], agg['c'])

    qs = _lines_qs(account_ids=[account_id], start=start, end=end).select_related(
        'journal_entry'
    ).order_by('journal_entry__entry_date', 'journal_entry__id', 'id')

    rows = []
    running = opening
    for ln in qs:
        running = running + _signed_amount(
            account.account_type, ln.debit, ln.credit,
        )
        rows.append({
            'date': ln.journal_entry.entry_date,
            'entry_number': ln.journal_entry.entry_number,
            'memo': ln.journal_entry.memo,
            'source_type': ln.journal_entry.source_type,
            'description': ln.description,
            'debit': ln.debit,
            'credit': ln.credit,
            'balance': running,
        })

    return {
        'account': account,
        'opening_balance': opening,
        'closing_balance': running,
        'rows': rows,
    }


def _one_day():
    from datetime import timedelta
    return timedelta(days=1)


# ------------------------------------------------------------
# 2. Trial Balance
# ------------------------------------------------------------

def trial_balance(*, as_of=None):
    """
    Return list of {account, debit, credit} for every account with movement.

    A Trial Balance is always debits == credits if the underlying journals
    are balanced. If they are not, this raises rather than presenting
    a misleading report.
    """
    qs = _lines_qs(end=as_of).values(
        'account_id',
        'account__account_code',
        'account__account_name',
        'account__account_type',
    ).annotate(
        debit=Coalesce(Sum('debit'), ZERO),
        credit=Coalesce(Sum('credit'), ZERO),
    ).order_by('account__account_code')

    rows = []
    total_d = ZERO
    total_c = ZERO
    for r in qs:
        d = r['debit'] or ZERO
        c = r['credit'] or ZERO
        if d == ZERO and c == ZERO:
            continue
        # On a trial balance each account appears on one side only.
        net = d - c
        if net > ZERO:
            rows.append({
                'account_code': r['account__account_code'],
                'account_name': r['account__account_name'],
                'account_type': r['account__account_type'],
                'debit': net,
                'credit': ZERO,
            })
            total_d += net
        elif net < ZERO:
            rows.append({
                'account_code': r['account__account_code'],
                'account_name': r['account__account_name'],
                'account_type': r['account__account_type'],
                'debit': ZERO,
                'credit': -net,
            })
            total_c += -net

    if total_d != total_c:
        raise ValueError(
            f'Trial Balance does not balance: Dr {total_d} vs Cr {total_c}. '
            f'Data integrity is compromised.'
        )

    return {
        'as_of': as_of,
        'rows': rows,
        'total_debits': total_d,
        'total_credits': total_c,
    }


# ------------------------------------------------------------
# 3. Balance Sheet
# ------------------------------------------------------------

def balance_sheet(*, as_of=None):
    """
    Return {assets, liabilities, equity, totals} as of a date.

    Assets = Liabilities + Equity (must balance to the cent).
    """
    tb = trial_balance(as_of=as_of)

    assets = [r for r in tb['rows'] if r['account_type'] == 'ASSET']
    liabilities = [r for r in tb['rows'] if r['account_type'] == 'LIABILITY']
    equity = [r for r in tb['rows'] if r['account_type'] == 'EQUITY']

    # Income and expense are closed into equity for the balance sheet,
    # because no year-end close has been posted yet. We add retained
    # profit as a separate line so the sheet balances.
    income_rows = [r for r in tb['rows'] if r['account_type'] == 'INCOME']
    expense_rows = [r for r in tb['rows'] if r['account_type'] == 'EXPENSE']

    total_income = sum(
        (r['credit'] - r['debit'] for r in income_rows), ZERO,
    )
    total_expenses = sum(
        (r['debit'] - r['credit'] for r in expense_rows), ZERO,
    )
    net_profit = total_income - total_expenses

    total_assets = sum((r['debit'] - r['credit'] for r in assets), ZERO)
    total_liabilities = sum((r['credit'] - r['debit'] for r in liabilities), ZERO)
    total_equity = sum((r['credit'] - r['debit'] for r in equity), ZERO) + net_profit

    if total_assets != total_liabilities + total_equity:
        raise ValueError(
            f'Balance Sheet does not balance: '
            f'Assets {total_assets} vs Liabilities + Equity '
            f'{total_liabilities + total_equity}.'
        )

    return {
        'as_of': as_of,
        'assets': assets,
        'liabilities': liabilities,
        'equity': equity,
        'net_profit_for_period': net_profit,
        'total_assets': total_assets,
        'total_liabilities': total_liabilities,
        'total_equity': total_equity,
    }


# ------------------------------------------------------------
# 4. Income Statement
# ------------------------------------------------------------

def income_statement(*, start, end):
    """
    Return {income_rows, expense_rows, totals} for a period.
    """
    qs = _lines_qs(start=start, end=end).filter(
        account__account_type__in=('INCOME', 'EXPENSE'),
    ).values(
        'account_id',
        'account__account_code',
        'account__account_name',
        'account__account_type',
    ).annotate(
        debit=Coalesce(Sum('debit'), ZERO),
        credit=Coalesce(Sum('credit'), ZERO),
    ).order_by('account__account_code')

    income_rows = []
    expense_rows = []
    total_income = ZERO
    total_expense = ZERO

    for r in qs:
        if r['account__account_type'] == 'INCOME':
            amount = r['credit'] - r['debit']
            if amount == ZERO:
                continue
            income_rows.append({
                'account_code': r['account__account_code'],
                'account_name': r['account__account_name'],
                'amount': amount,
            })
            total_income += amount
        else:
            amount = r['debit'] - r['credit']
            if amount == ZERO:
                continue
            expense_rows.append({
                'account_code': r['account__account_code'],
                'account_name': r['account__account_name'],
                'amount': amount,
            })
            total_expense += amount

    return {
        'start': start,
        'end': end,
        'income_rows': income_rows,
        'expense_rows': expense_rows,
        'total_income': total_income,
        'total_expense': total_expense,
        'net_profit': total_income - total_expense,
    }


# ------------------------------------------------------------
# 5. Cashbook (all cash/bank/mpesa accounts)
# ------------------------------------------------------------

def cashbook(*, start, end, account_ids=None):
    """
    Transactions across all cash-equivalent accounts.
    If account_ids is None, derive from PaymentMethodAccount mappings.
    """
    from .models import PaymentMethodAccount

    if account_ids is None:
        account_ids = list(
            PaymentMethodAccount.objects
            .filter(is_active=True)
            .values_list('account_id', flat=True)
            .distinct()
        )

    rows = []
    total_in = ZERO
    total_out = ZERO

    qs = _lines_qs(
        start=start, end=end, account_ids=account_ids,
    ).select_related('journal_entry', 'account').order_by(
        'journal_entry__entry_date', 'journal_entry__id', 'id',
    )

    for ln in qs:
        rows.append({
            'date': ln.journal_entry.entry_date,
            'entry_number': ln.journal_entry.entry_number,
            'account': ln.account.account_code,
            'description': ln.description or ln.journal_entry.memo,
            'receipt_in': ln.debit,
            'payment_out': ln.credit,
        })
        total_in += ln.debit
        total_out += ln.credit

    return {
        'start': start,
        'end': end,
        'rows': rows,
        'total_in': total_in,
        'total_out': total_out,
        'net': total_in - total_out,
    }


# ------------------------------------------------------------
# 6. Journal Register
# ------------------------------------------------------------

def journal_register(*, start=None, end=None, source_type=None):
    """
    List journals with their debits, credits, source, status.
    """
    qs = JournalEntry.objects.filter(status__in=LIVE_STATUSES)
    if start:
        qs = qs.filter(entry_date__gte=start)
    if end:
        qs = qs.filter(entry_date__lte=end)
    if source_type:
        qs = qs.filter(source_type=source_type)
    qs = qs.order_by('entry_date', 'id')

    rows = []
    for je in qs:
        totals = je.lines.aggregate(
            d=Coalesce(Sum('debit'), ZERO),
            c=Coalesce(Sum('credit'), ZERO),
        )
        rows.append({
            'entry_number': je.entry_number,
            'entry_date': je.entry_date,
            'period': str(je.period),
            'source_type': je.source_type,
            'status': je.status,
            'memo': je.memo,
            'debits': totals['d'],
            'credits': totals['c'],
            'reversal_of': (
                je.reversal_of.entry_number if je.reversal_of_id else None
            ),
        })
    return {'rows': rows}


# ------------------------------------------------------------
# 7. Student fee statement
# ------------------------------------------------------------

def student_statement(*, student_id, as_of=None):
    """
    Fee ledger for one student from their unreversed charges and payments.
    This matches the balance shown on the student record, including legacy
    or draft transactions that do not yet have a journal entry.
    """
    student = Student.objects.get(pk=student_id)
    rows = []
    charges_total = ZERO
    payments_total = ZERO

    charges = FeeCharge.objects.filter(
        student=student,
        reversed_by_journal__isnull=True,
    )
    payments = FeePayment.objects.filter(
        student=student,
        reversed_by_journal__isnull=True,
    )
    if as_of is not None:
        charges = charges.filter(charge_date__lte=as_of)
        payments = payments.filter(payment_date__lte=as_of)

    transactions = []
    for charge in charges:
        charges_total += charge.amount
        transactions.append((
            charge.charge_date,
            charge.pk,
            0,
            {
                'date': charge.charge_date,
                'ref': charge.journal_entry.entry_number if charge.journal_entry_id else f'CHG-{charge.pk}',
                'description': charge.description,
                'charge': charge.amount,
                'payment': ZERO,
            },
        ))

    for payment in payments:
        payments_total += payment.amount
        transactions.append((
            payment.payment_date,
            payment.pk,
            1,
            {
                'date': payment.payment_date,
                'ref': (
                    payment.receipt_number
                    or (payment.journal_entry.entry_number if payment.journal_entry_id else '')
                    or payment.transaction_reference
                    or f'PAY-{payment.pk}'
                ),
                'description': payment.description or f'{payment.get_payment_method_display()} payment',
                'charge': ZERO,
                'payment': payment.amount,
            },
        ))

    rows = [transaction[3] for transaction in sorted(transactions, key=lambda row: row[:3])]

    balance = student.opening_balance + charges_total - payments_total

    return {
        'student': student,
        'opening_balance': student.opening_balance,
        'rows': rows,
        'total_charges': charges_total,
        'total_payments': payments_total,
        'closing_balance': balance,
    }


# ------------------------------------------------------------
# 8. Outstanding fees by student
# ------------------------------------------------------------

def outstanding_by_student(*, as_of=None):
    """
    For every active student, compute balance from the GL.
    Positive = owes school. Negative = credit. Zero = cleared.
    """
    students = Student.objects.filter(is_active=True).select_related('school_class')
    result = []
    for s in students:
        bal = _student_gl_balance(s, as_of=as_of)
        if bal != ZERO:
            result.append({
                'admission_number': s.admission_number,
                'name': f'{s.first_name} {s.last_name}',
                'school_class': str(s.school_class),
                'balance': bal,
            })
    return result


def _student_gl_balance(student, *, as_of=None):
    """Balance from GL-only, excluding unrecognised opening_balance if not posted."""
    qs = JournalEntry.objects.filter(
        Q(fee_charges__student=student)
        | Q(fee_payments__student=student)
        | Q(reversal_of__fee_charges__student=student)
        | Q(reversal_of__fee_payments__student=student),
        status__in=LIVE_STATUSES,
    ).distinct()
    if as_of is not None:
        qs = qs.filter(entry_date__lte=as_of)
    agg = JournalLine.objects.filter(
        journal_entry__in=qs,
        account__account_code__startswith='11',
    ).aggregate(
        d=Coalesce(Sum('debit'), ZERO),
        c=Coalesce(Sum('credit'), ZERO),
    )
    opening_balance = (
        student.opening_balance
        if as_of is None or student.admission_date <= as_of
        else ZERO
    )
    return opening_balance + (agg['d'] or ZERO) - (agg['c'] or ZERO)


# ------------------------------------------------------------
# 9. Outstanding fees by class
# ------------------------------------------------------------

def outstanding_by_class(*, as_of=None):
    by_class = {}
    for s in Student.objects.filter(is_active=True).select_related('school_class'):
        key = str(s.school_class)
        bal = _student_gl_balance(s, as_of=as_of)
        if key not in by_class:
            by_class[key] = {'class': key, 'students': 0, 'total': ZERO}
        by_class[key]['students'] += 1
        by_class[key]['total'] += bal
    return sorted(by_class.values(), key=lambda r: r['class'])


# ------------------------------------------------------------
# 10. Fee collection report
# ------------------------------------------------------------

def fee_collection(*, start, end):
    """
    Total collected by payment method in the period, from the GL.
    """
    qs = JournalEntry.objects.filter(
        source_type='FEE_PAYMENT',
        status__in=LIVE_STATUSES,
        entry_date__gte=start,
        entry_date__lte=end,
    )
    by_method = {}
    total = ZERO
    for je in qs.prefetch_related('lines', 'fee_payments'):
        for fp in je.fee_payments.all():
            by_method[fp.payment_method] = (
                by_method.get(fp.payment_method, ZERO) + fp.amount
            )
            total += fp.amount
    return {
        'start': start,
        'end': end,
        'by_method': by_method,
        'total': total,
    }