# ============================================================
# UMOJA SENIOR SCHOOL — ACCOUNTING POSTING SERVICE
# ============================================================
# ALL financial writes MUST go through this module.
# Models must never be saved directly for fees/journals.
# Every public function is atomic and idempotent where applicable.
# ============================================================

from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from .models import (
    AccountingPeriod,
    ChartOfAccount,
    FeeCharge,
    FeePayment,
    FinancialYear,
    JournalEntry,
    JournalLine,
    PaymentMethodAccount,
    Student,
    SystemAccountMapping,
)


ZERO = Decimal('0.00')


# ------------------------------------------------------------
# Internal helpers
# ------------------------------------------------------------

def _get_system_account(key):
    """Return the ChartOfAccount mapped to a system key, or raise."""
    try:
        return SystemAccountMapping.objects.select_related('account').get(key=key).account
    except SystemAccountMapping.DoesNotExist:
        raise ValidationError(
            f"System account '{key}' is not configured. "
            f"Create a SystemAccountMapping before posting."
        )


def _get_period_for_date(entry_date, *, lock=False):
    """
    Return the OPEN AccountingPeriod covering entry_date.
    Raises if no period exists or the period/year is CLOSED.
    """
    qs = AccountingPeriod.objects.select_related('financial_year').filter(
        start_date__lte=entry_date,
        end_date__gte=entry_date,
    )
    if lock:
        qs = qs.select_for_update()
    period = qs.first()
    if period is None:
        raise ValidationError(
            f"No accounting period covers {entry_date}. Create one first."
        )
    if period.status != 'OPEN':
        raise ValidationError(
            f"Accounting period '{period.name}' is CLOSED. "
            f"Cannot post dated {entry_date}."
        )
    if period.financial_year.is_closed:
        raise ValidationError(
            f"Financial year '{period.financial_year.name}' is CLOSED."
        )
    return period


def _next_entry_number():
    """
    Atomic, gap-free-ish sequence. Uses the max existing number.
    Must be called inside a transaction.
    """
    last = (
        JournalEntry.objects
        .select_for_update()
        .order_by('-id')
        .values_list('entry_number', flat=True)
        .first()
    )
    if not last:
        return 'JE-000001'
    try:
        n = int(last.split('-')[-1])
    except (ValueError, IndexError):
        n = JournalEntry.objects.count()
    return f'JE-{n + 1:06d}'


def _create_entry(*, entry_date, period, source_type, memo='',
                  external_reference='', reversal_of=None, posted_by=''):
    """Create a DRAFT JournalEntry with an auto number."""
    return JournalEntry.objects.create(
        entry_number=_next_entry_number(),
        entry_date=entry_date,
        period=period,
        financial_year=period.financial_year,
        status='DRAFT',
        source_type=source_type,
        memo=memo,
        external_reference=external_reference,
        reversal_of=reversal_of,
        posted_by=posted_by,
    )


def _add_line(entry, account, *, debit=ZERO, credit=ZERO, description=''):
    """Add one side of a double entry to a DRAFT entry."""
    JournalLine.objects.create(
        journal_entry=entry,
        account=account,
        debit=debit,
        credit=credit,
        description=description,
    )


def _validate_balanced(entry):
    totals = entry.lines.aggregate(d=Sum('debit'), c=Sum('credit'))
    d = totals['d'] or ZERO
    c = totals['c'] or ZERO
    if d != c:
        raise ValidationError(
            f"Journal {entry.entry_number} is unbalanced: "
            f"debits {d} != credits {c}."
        )
    if d == ZERO:
        raise ValidationError(
            f"Journal {entry.entry_number} has no value. "
            f"A journal must have at least one debit and one credit."
        )


def _post(entry, *, posted_by=''):
    """Validate balance and flip DRAFT -> POSTED. Must be inside atomic()."""
    _validate_balanced(entry)
    entry.status = 'POSTED'
    entry.posted_at = timezone.now()
    entry.posted_by = posted_by or entry.posted_by or 'system'
    entry.save(update_fields=['status', 'posted_at', 'posted_by', 'updated_at'])
    return entry


# ------------------------------------------------------------
# PUBLIC API — Cash/bank transfers
# ------------------------------------------------------------

@transaction.atomic
def post_cash_transfer(
    *,
    source_account_id,
    destination_account_id,
    amount,
    transfer_date,
    memo,
    external_reference='',
    posted_by='',
):
    try:
        amount = Decimal(str(amount))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValidationError('Transfer amount must be a valid decimal amount.') from exc
    if not amount.is_finite() or amount <= ZERO or amount.as_tuple().exponent < -2:
        raise ValidationError('Transfer amount must be positive and have at most 2 decimal places.')
    if source_account_id == destination_account_id:
        raise ValidationError('Source and destination accounts must be different.')

    try:
        accounts = {
            account.pk: account
            for account in ChartOfAccount.objects.select_for_update().filter(
                pk__in=(source_account_id, destination_account_id),
                is_active=True,
            )
        }
        source = accounts[source_account_id]
        destination = accounts[destination_account_id]
    except (KeyError, TypeError):
        raise ValidationError('Select active source and destination accounts.')

    if source.account_type != 'ASSET' or destination.account_type != 'ASSET':
        raise ValidationError('Cash transfers can only use asset accounts.')
    mapped_account_ids = set(PaymentMethodAccount.objects.filter(
        is_active=True,
        account_id__in=(source.pk, destination.pk),
    ).values_list('account_id', flat=True))
    if source.pk not in mapped_account_ids or destination.pk not in mapped_account_ids:
        raise ValidationError(
            'Both accounts must be mapped to active payment methods to appear in the cashbook.'
        )

    period = _get_period_for_date(transfer_date, lock=True)
    entry = _create_entry(
        entry_date=transfer_date,
        period=period,
        source_type='CASH_TRANSFER',
        memo=f'Cash transfer: {memo}',
        external_reference=external_reference,
        posted_by=posted_by,
    )
    _add_line(
        entry,
        destination,
        debit=amount,
        description=f'Transfer in from {source.account_code}',
    )
    _add_line(
        entry,
        source,
        credit=amount,
        description=f'Transfer out to {destination.account_code}',
    )
    return _post(entry, posted_by=posted_by)


# ------------------------------------------------------------
# PUBLIC API — Fee charges
# ------------------------------------------------------------

@transaction.atomic
def post_fee_charge(*, fee_charge_id, posted_by=''):
    """
    Post a FeeCharge to the GL.

    Treatment (deferred-income model, C2):
        Dr  Fees Receivable           amount
        Cr  Deferred Fee Income       amount

    Income is recognized separately by recognize_fee_income().
    Idempotent: a POSTED charge is returned unchanged.
    """
    charge = (
        FeeCharge.objects
        .select_for_update()
        .select_related('student')
        .get(pk=fee_charge_id)
    )

    if charge.posting_status == 'POSTED':
        charge.refresh_from_db()
        return charge
    if charge.posting_status == 'REVERSED':
        raise ValidationError('Cannot re-post a reversed fee charge.')

    period = _get_period_for_date(charge.charge_date, lock=True)
    receivable = _get_system_account('FEES_RECEIVABLE')
    deferred = _get_system_account('DEFERRED_FEE_INCOME')

    entry = _create_entry(
        entry_date=charge.charge_date,
        period=period,
        source_type='FEE_CHARGE',
        memo=f'Fee charge: {charge.description}',
        external_reference=f'FEE_CHARGE:{charge.pk}',
        posted_by=posted_by,
    )
    _add_line(entry, receivable, debit=charge.amount,
              description=f'Receivable — {charge.student.admission_number}')
    _add_line(entry, deferred, credit=charge.amount,
              description=f'Deferred income — {charge.student.admission_number}')

    _post(entry, posted_by=posted_by)

    charge.journal_entry = entry
    charge.posting_status = 'POSTED'
    charge.save(update_fields=['journal_entry', 'posting_status'])

    charge.refresh_from_db()
    return charge


# ------------------------------------------------------------
# PUBLIC API — Fee payments
# ------------------------------------------------------------

@transaction.atomic
def post_fee_payment(*, fee_payment_id, posted_by=''):
    """
    Post a FeePayment to the GL.

    Treatment:
        Dr  <cash/bank/mpesa per PaymentMethodAccount>   amount
        Cr  Fees Receivable                              min(amount, balance_due)
        Cr  Student Credit Liability                     max(0, amount - balance_due)

    Overpayment split per C4. Idempotent per idempotency_key.
    Locks the student row to avoid race conditions on balance calc.
    """
    payment = (
        FeePayment.objects
        .select_for_update()
        .select_related('student')
        .get(pk=fee_payment_id)
    )

    if payment.posting_status == 'POSTED':
        payment.refresh_from_db()
        return payment
    if payment.posting_status == 'REVERSED':
        raise ValidationError('Cannot re-post a reversed payment.')

    if payment.idempotency_key:
        existing = FeePayment.objects.filter(
            idempotency_key=payment.idempotency_key
        ).exclude(pk=payment.pk).first()
        if existing:
            raise ValidationError(
                f"Duplicate payment blocked: idempotency_key "
                f"'{payment.idempotency_key}' already used by payment {existing.pk}."
            )

    period = _get_period_for_date(payment.payment_date, lock=True)

    try:
        method_map = PaymentMethodAccount.objects.select_related('account').get(
            payment_method=payment.payment_method,
            financial_year=period.financial_year,
            is_active=True,
        )
    except PaymentMethodAccount.DoesNotExist:
        try:
            method_map = PaymentMethodAccount.objects.select_related('account').get(
                payment_method=payment.payment_method,
                financial_year__isnull=True,
                is_active=True,
            )
        except PaymentMethodAccount.DoesNotExist:
            raise ValidationError(
                f"No PaymentMethodAccount mapping for '{payment.payment_method}'. "
                f"Configure it before posting."
            )
    cash_account = method_map.account

    receivable = _get_system_account('FEES_RECEIVABLE')
    credit_liability = _get_system_account('STUDENT_CREDIT_LIABILITY')

    student = Student.objects.select_for_update().get(pk=payment.student_id)
    charges_total = (
        FeeCharge.objects.filter(student=student, posting_status='POSTED')
        .aggregate(s=Sum('amount'))['s'] or ZERO
    )
    payments_total = (
        FeePayment.objects.filter(student=student, posting_status='POSTED')
        .exclude(pk=payment.pk)
        .aggregate(s=Sum('amount'))['s'] or ZERO
    )
    balance_due = student.opening_balance + charges_total - payments_total
    if balance_due < ZERO:
        balance_due = ZERO

    to_receivable = min(payment.amount, balance_due)
    to_credit = payment.amount - to_receivable

    entry = _create_entry(
        entry_date=payment.payment_date,
        period=period,
        source_type='FEE_PAYMENT',
        memo=f'Fee payment {payment.receipt_number or payment.pk}',
        external_reference=f'FEE_PAYMENT:{payment.pk}',
        posted_by=posted_by,
    )
    _add_line(entry, cash_account, debit=payment.amount,
              description=f'{payment.payment_method} receipt')
    if to_receivable > ZERO:
        _add_line(entry, receivable, credit=to_receivable,
                  description=f'Settle receivable — {student.admission_number}')
    if to_credit > ZERO:
        _add_line(entry, credit_liability, credit=to_credit,
                  description=f'Student credit — {student.admission_number}')

    _post(entry, posted_by=posted_by)

    payment.journal_entry = entry
    payment.posting_status = 'POSTED'
    payment.save(update_fields=['journal_entry', 'posting_status'])

    payment.refresh_from_db()
    return payment


# ------------------------------------------------------------
# PUBLIC API — Reversal (IAS 8)
# ------------------------------------------------------------

@transaction.atomic
def reverse_journal(*, journal_entry_id, reason, posted_by=''):
    """
    Reverse a POSTED journal by creating a mirror journal.
    Original is marked REVERSED, never deleted. No net effect on balances.
    """
    original = (
        JournalEntry.objects
        .select_for_update()
        .get(pk=journal_entry_id)
    )
    if original.status != 'POSTED':
        raise ValidationError('Only POSTED journals can be reversed.')
    if original.reversals.exists():
        raise ValidationError('This journal has already been reversed.')

    # Snapshot original lines BEFORE creating the reversal.
    original_lines = list(original.lines.all())
    if not original_lines:
        raise ValidationError(
            f'Journal {original.entry_number} has no lines to reverse.'
        )

    rev_date = timezone.localdate()
    period = _get_period_for_date(rev_date, lock=True)

    reversal = _create_entry(
        entry_date=rev_date,
        period=period,
        source_type='FEE_REVERSAL',
        memo=f'REVERSAL of {original.entry_number}: {reason}',
        external_reference=f'REVERSAL_OF:{original.entry_number}',
        reversal_of=original,
        posted_by=posted_by,
    )
    for line in original_lines:
        _add_line(
            reversal, line.account,
            debit=line.credit,
            credit=line.debit,
            description=f'Reversal: {line.description}',
        )

    _post(reversal, posted_by=posted_by)

    original.status = 'REVERSED'
    original.save(update_fields=['status', 'updated_at'])

    if original.source_type == 'FEE_PAYMENT':
        FeePayment.objects.filter(journal_entry=original).update(
            posting_status='REVERSED', reversed_by_journal=reversal,
        )
    elif original.source_type == 'FEE_CHARGE':
        FeeCharge.objects.filter(journal_entry=original).update(
            posting_status='REVERSED', reversed_by_journal=reversal,
        )

    return reversal


# ------------------------------------------------------------
# PUBLIC API — Revenue recognition (C2, IFRS 15)
# ------------------------------------------------------------

@transaction.atomic
def recognize_fee_income(*, charge_ids, recognition_date, posted_by=''):
    """
    Move deferred income to recognized income for the given charges.

        Dr  Deferred Fee Income      total
        Cr  Fee Income               total

    Marks each charge.recognized_date = recognition_date.
    """
    if not charge_ids:
        raise ValidationError('No charges supplied for recognition.')

    period = _get_period_for_date(recognition_date, lock=True)
    deferred = _get_system_account('DEFERRED_FEE_INCOME')
    income = _get_system_account('FEE_INCOME')

    charges = list(
        FeeCharge.objects
        .select_for_update()
        .filter(pk__in=charge_ids, posting_status='POSTED',
                recognized_date__isnull=True)
    )
    if not charges:
        raise ValidationError(
            'No eligible charges (must be POSTED and unrecognized).'
        )

    total = sum((c.amount for c in charges), ZERO)
    if total <= ZERO:
        raise ValidationError('Recognizable total must be positive.')

    entry = _create_entry(
        entry_date=recognition_date,
        period=period,
        source_type='MANUAL',
        memo='Fee income recognition',
        external_reference=f'RECOGNITION:{recognition_date}',
        posted_by=posted_by,
    )
    _add_line(entry, deferred, debit=total, description='Deferred released')
    _add_line(entry, income, credit=total, description='Fee income recognized')
    _post(entry, posted_by=posted_by)

    for c in charges:
        c.recognized_date = recognition_date
        c.save(update_fields=['recognized_date'])

    return entry


# ------------------------------------------------------------
# PUBLIC API — Opening balances (C3)
# ------------------------------------------------------------

@transaction.atomic
def post_student_opening_balances(*, financial_year_id, posted_by=''):
    """
    Post one opening journal per student with opening_balance != 0.

        Dr  Fees Receivable           opening_balance
        Cr  Opening Balance Equity    opening_balance

    Only runs into the earliest OPEN period of the year.
    Idempotent: skips students who already have an OPENING_BALANCE journal.
    """
    fy = FinancialYear.objects.select_for_update().get(pk=financial_year_id)
    if fy.is_closed:
        raise ValidationError('Financial year is closed.')

    earliest = (
        AccountingPeriod.objects
        .filter(financial_year=fy, status='OPEN')
        .order_by('start_date')
        .first()
    )
    if not earliest:
        raise ValidationError('No OPEN period in this financial year.')

    receivable = _get_system_account('FEES_RECEIVABLE')
    equity = _get_system_account('OPENING_BALANCE_EQUITY')

    students = Student.objects.select_for_update().filter(
        opening_balance__gt=ZERO, is_active=True,
    )

    posted = 0
    for student in students:
        if JournalEntry.objects.filter(
            source_type='OPENING_BALANCE',
            external_reference=f'OPENING:{student.pk}:{fy.pk}',
        ).exists():
            continue

        entry = _create_entry(
            entry_date=earliest.start_date,
            period=earliest,
            source_type='OPENING_BALANCE',
            memo=f'Opening balance — {student.admission_number}',
            external_reference=f'OPENING:{student.pk}:{fy.pk}',
            posted_by=posted_by,
        )
        _add_line(entry, receivable, debit=student.opening_balance,
                  description=f'Opening receivable — {student.admission_number}')
        _add_line(entry, equity, credit=student.opening_balance,
                  description=f'Opening equity — {student.admission_number}')
        _post(entry, posted_by=posted_by)
        posted += 1

    return posted
@transaction.atomic
def bulk_generate_invoices(*, school_class_id, amount, description, charge_date, posted_by):
    """
    Charges every active student in a specific class the same amount
    and instantly posts them to the General Ledger.
    """
    from myapp.models import SchoolClass, Student, FeeCharge
    
    try:
        school_class = SchoolClass.objects.get(pk=school_class_id)
    except SchoolClass.DoesNotExist:
        raise ValidationError("Class not found.")

    students = Student.objects.filter(school_class=school_class, is_active=True)
    if not students.exists():
        raise ValidationError("No active students in this class.")

    posted_count = 0
    errors = []

    for student in students:
        try:
            # 1. Create the charge
            charge = FeeCharge.objects.create(
                student=student,
                description=description,
                amount=amount,
                charge_date=charge_date,
            )
            # 2. Post it to the GL immediately using your existing engine
            post_fee_charge(fee_charge_id=charge.pk, posted_by=posted_by)
            posted_count += 1
        except Exception as e:
            errors.append(f"{student.admission_number}: {str(e)}")

    return posted_count, errors
@transaction.atomic
def record_petty_cash_expense(*, amount, description, expense_account_id, expense_date, posted_by):
    """
    Records a small cash expense (e.g., buying chalk).
    Posts: Dr Expense / Cr Cash
    """
    from myapp.models import ChartOfAccount
    
    try:
        expense_acc = ChartOfAccount.objects.get(pk=expense_account_id)
        if expense_acc.account_type != 'EXPENSE':
            raise ValidationError("Selected account must be an EXPENSE account.")
    except ChartOfAccount.DoesNotExist:
        raise ValidationError("Expense account not found.")

    period = _get_period_for_date(expense_date, lock=True)
    cash_acc = _get_system_account('CASH') # Gets your mapped Cash account

    entry = _create_entry(
        entry_date=expense_date,
        period=period,
        source_type='MANUAL',
        memo=f"Petty Cash: {description}",
        posted_by=posted_by,
    )
    
    _add_line(entry, expense_acc, debit=amount, description=description)
    _add_line(entry, cash_acc, credit=amount, description="Cash paid")
    
    _post(entry, posted_by=posted_by)
    return entry