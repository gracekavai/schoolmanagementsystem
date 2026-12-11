# ============================================================
# UMOJA SENIOR SCHOOL – COMPLETE ACCOUNTING MODELS
# ============================================================
# Every existing model, field and related_name is preserved.
# New accounting infrastructure is additive (nullable FKs /
# new models) so existing serializers, views and the React
# frontend keep working.
# ============================================================

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Sum, Q
from django.db.models.functions import Coalesce
from django.utils import timezone


# ==========================================
# 1. SCHOOL CLASSES  (UNCHANGED)
# ==========================================

class SchoolClass(models.Model):

    GRADE_CHOICES = [
        ('10', 'Grade 10'),
        ('11', 'Grade 11'),
        ('12', 'Grade 12'),
    ]

    grade = models.CharField(max_length=2, choices=GRADE_CHOICES)

    stream = models.CharField(max_length=30, blank=True, default='')

    class Meta:
        ordering = ['grade', 'stream']
        constraints = [
            models.UniqueConstraint(
                fields=['grade', 'stream'],
                name='unique_school_class'
            )
        ]

    def __str__(self):
        return f"Grade {self.grade}" + (
            f" {self.stream}" if self.stream else ""
        )


# ==========================================
# 2. STUDENTS  (FIELDS UNCHANGED)
# ==========================================

class Student(models.Model):

    admission_number = models.CharField(max_length=30, unique=True)

    first_name = models.CharField(max_length=100)

    middle_name = models.CharField(max_length=100, blank=True)

    last_name = models.CharField(max_length=100)

    school_class = models.ForeignKey(
        SchoolClass,
        on_delete=models.PROTECT,
        related_name='students'
    )

    admission_date = models.DateField(default=timezone.localdate)

    # Positive = amount owed
    # Negative = student has credit/overpayment
    opening_balance = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0.00')
    )

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['admission_number']

    def __str__(self):
        return f"{self.admission_number} - {self.first_name} {self.last_name}"

    # ---- [FIXED] use the correct FK name: reversed_by_journal ----
    @property
    def total_charges(self):
        return self.fee_charges.filter(
            reversed_by_journal__isnull=True
        ).aggregate(
            total=Coalesce(Sum('amount'), Decimal('0.00'))
        )['total']

    @property
    def total_payments(self):
        return self.fee_payments.filter(
            reversed_by_journal__isnull=True
        ).aggregate(
            total=Coalesce(Sum('amount'), Decimal('0.00'))
        )['total']

    @property
    def balance(self):
        # Positive = owes school, Negative = credit / overpayment
        return (
            self.opening_balance
            + self.total_charges
            - self.total_payments
        )


# ==========================================
# 3. FEE STRUCTURES  (UNCHANGED)
# ==========================================

class FeeStructure(models.Model):

    GRADE_CHOICES = [
        ('10', 'Grade 10'),
        ('11', 'Grade 11'),
        ('12', 'Grade 12'),
    ]

    grade = models.CharField(max_length=2, choices=GRADE_CHOICES)

    academic_year = models.PositiveIntegerField()

    amount = models.DecimalField(max_digits=12, decimal_places=2)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['academic_year', 'grade']
        constraints = [
            models.UniqueConstraint(
                fields=['grade', 'academic_year'],
                name='unique_grade_fee_per_year'
            )
        ]

    def __str__(self):
        return f"Grade {self.grade} - {self.academic_year} - KSh {self.amount}"


# ==========================================
# 4. STUDENT FEE CHARGES  (FIELDS PRESERVED)
# ==========================================

class FeeCharge(models.Model):

    POSTING_STATUS = [
        ('DRAFT', 'Draft'),
        ('POSTED', 'Posted'),
        ('REVERSED', 'Reversed'),
    ]

    student = models.ForeignKey(
        Student,
        on_delete=models.PROTECT,
        related_name='fee_charges'
    )

    fee_structure = models.ForeignKey(
        FeeStructure,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='charges'
    )

    description = models.CharField(max_length=200)

    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
    )

    charge_date = models.DateField(default=timezone.localdate)

    created_at = models.DateTimeField(auto_now_add=True)

    # ---------- ACCOUNTING LINK FIELDS ----------

    posting_status = models.CharField(
        max_length=10,
        choices=POSTING_STATUS,
        default='DRAFT',
        db_index=True,
    )

    journal_entry = models.ForeignKey(
        'JournalEntry',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='fee_charges',
    )

    reversed_by_journal = models.ForeignKey(
        'JournalEntry',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='reversed_fee_charges',
    )

    recognized_date = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ['-charge_date', '-id']
        constraints = [
            models.UniqueConstraint(
                fields=['student', 'description', 'amount', 'charge_date'],
                name='unique_fee_charge_per_student_day',
            ),
        ]

    def __str__(self):
        return f"{self.student.admission_number} - KSh {self.amount}"

    def clean(self):
        if self.amount is not None and self.amount <= Decimal('0.00'):
            raise ValidationError({'amount': 'Charge amount must be positive.'})

    def delete(self, *args, **kwargs):
        if self.posting_status == 'POSTED':
            raise ValidationError(
                'Posted fee charges cannot be deleted. Reverse them instead.'
            )
        return super().delete(*args, **kwargs)


# ==========================================
# 5. STUDENT PAYMENTS  (FIELDS PRESERVED)
# ==========================================

class FeePayment(models.Model):

    PAYMENT_METHODS = [
        ('CASH', 'Cash'),
        ('MPESA', 'M-Pesa'),
        ('BANK', 'Bank Transfer'),
        ('CHEQUE', 'Cheque'),
        ('OTHER', 'Other'),
    ]

    POSTING_STATUS = [
        ('DRAFT', 'Draft'),
        ('POSTED', 'Posted'),
        ('REVERSED', 'Reversed'),
    ]

    student = models.ForeignKey(
        Student,
        on_delete=models.PROTECT,
        related_name='fee_payments'
    )

    receipt_number = models.CharField(
        max_length=50,
        unique=True,
        null=True,
        blank=True
    )

    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
    )

    payment_method = models.CharField(
        max_length=20,
        choices=PAYMENT_METHODS,
        default='CASH'
    )

    transaction_reference = models.CharField(max_length=100, blank=True)

    payment_date = models.DateField(default=timezone.localdate)

    description = models.CharField(max_length=200, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    # ---------- ACCOUNTING LINK FIELDS ----------

    posting_status = models.CharField(
        max_length=10,
        choices=POSTING_STATUS,
        default='DRAFT',
        db_index=True,
    )

    journal_entry = models.ForeignKey(
        'JournalEntry',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='fee_payments',
    )

    reversed_by_journal = models.ForeignKey(
        'JournalEntry',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='reversed_fee_payments',
    )

    idempotency_key = models.CharField(
        max_length=128,
        null=True,
        blank=True,
        unique=True,
        help_text='Set by payment posting service to prevent duplicates.',
    )

    class Meta:
        ordering = ['-payment_date', '-id']

    def __str__(self):
        return f"{self.receipt_number or 'Unnumbered'} - {self.student.admission_number} - KSh {self.amount}"

    def clean(self):
        if self.amount is not None and self.amount <= Decimal('0.00'):
            raise ValidationError({'amount': 'Payment amount must be positive.'})

    def delete(self, *args, **kwargs):
        if self.posting_status == 'POSTED':
            raise ValidationError(
                'Posted payments cannot be deleted. Reverse them instead.'
            )
        return super().delete(*args, **kwargs)


# ==========================================
# 6. CHART OF ACCOUNTS  (FIELDS PRESERVED)
# ==========================================

class ChartOfAccount(models.Model):

    ACCOUNT_TYPES = [
        ('ASSET', 'Asset'),
        ('LIABILITY', 'Liability'),
        ('EQUITY', 'Equity'),
        ('INCOME', 'Income'),
        ('EXPENSE', 'Expense'),
    ]

    account_code = models.CharField(max_length=20, unique=True)

    account_name = models.CharField(max_length=150)

    account_type = models.CharField(max_length=20, choices=ACCOUNT_TYPES)

    description = models.TextField(blank=True)

    parent_account = models.ForeignKey(
        'self',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='sub_accounts'
    )

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['account_code']

    def __str__(self):
        return f"{self.account_code} - {self.account_name}"

    @property
    def normal_balance(self):
        if self.account_type in ('ASSET', 'EXPENSE'):
            return 'DEBIT'
        return 'CREDIT'

    def clean(self):
        if self.parent_account_id and self.parent_account:
            if self.parent_account.account_type != self.account_type:
                raise ValidationError({
                    'parent_account':
                        'A sub-account must have the same account_type as its parent.'
                })

    def delete(self, *args, **kwargs):
        if self.journal_lines.exists():
            raise ValidationError(
                'Accounts with journal entries cannot be deleted. Deactivate instead.'
            )
        return super().delete(*args, **kwargs)


# ==========================================
# 7. FINANCIAL YEARS  (FIELDS PRESERVED)
# ==========================================

class FinancialYear(models.Model):

    name = models.CharField(max_length=100, unique=True)

    start_date = models.DateField()

    end_date = models.DateField()

    is_active = models.BooleanField(default=False)

    is_closed = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-start_date']

    def clean(self):
        if self.start_date and self.end_date:
            if self.end_date <= self.start_date:
                raise ValidationError(
                    'Financial year end date must be after start date.'
                )

        overlapping = FinancialYear.objects.exclude(pk=self.pk).filter(
            start_date__lte=self.end_date,
            end_date__gte=self.start_date
        )

        if overlapping.exists():
            raise ValidationError('Financial years cannot overlap.')

        if self.is_closed and self.is_active:
            raise ValidationError('A closed financial year cannot be active.')

    def __str__(self):
        return self.name


# ==========================================
# 8. ACCOUNTING PERIODS  (FIELDS PRESERVED)
# ==========================================

class AccountingPeriod(models.Model):

    STATUS_CHOICES = [
        ('OPEN', 'Open'),
        ('CLOSED', 'Closed'),
    ]

    financial_year = models.ForeignKey(
        FinancialYear,
        on_delete=models.PROTECT,
        related_name='periods'
    )

    name = models.CharField(max_length=50)

    start_date = models.DateField()

    end_date = models.DateField()

    status = models.CharField(
        max_length=10,
        choices=STATUS_CHOICES,
        default='OPEN'
    )

    closed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    

    class Meta:
        ordering = ['start_date']
        constraints = [
            models.UniqueConstraint(
                fields=['financial_year', 'name'],
                name='unique_period_name_per_year'
            ),
        ]

    def clean(self):
        if self.start_date and self.end_date:
            if self.end_date < self.start_date:
                raise ValidationError(
                    'Period end date cannot be before start date.'
                )

            if self.financial_year_id:
                if (
                    self.start_date < self.financial_year.start_date
                    or self.end_date > self.financial_year.end_date
                ):
                    raise ValidationError(
                        'Accounting period must fall within its financial year.'
                    )

        if self.status == 'CLOSED' and not self.closed_at:
            self.closed_at = timezone.now()

        if self.status == 'OPEN':
            self.closed_at = None

    def __str__(self):
        return f"{self.name} - {self.financial_year.name}"


# ============================================================
# ============  GENERAL LEDGER MODELS  =======================
# ============================================================

class JournalEntry(models.Model):
    """
    A double-entry journal. Every line belongs to exactly one entry.
    Immutability is enforced in save()/delete() after posting.
    """

    STATUS = [
        ('DRAFT', 'Draft'),
        ('POSTED', 'Posted'),
        ('REVERSED', 'Reversed'),
    ]

    SOURCE_TYPES = [
        ('MANUAL', 'Manual'),
        ('FEE_CHARGE', 'Fee Charge'),
        ('FEE_PAYMENT', 'Fee Payment'),
        ('FEE_REVERSAL', 'Fee Reversal'),
        ('CASH_TRANSFER', 'Cash/Bank Transfer'),
        ('OPENING_BALANCE', 'Opening Balance'),
        ('YEAR_CLOSE', 'Year Close'),
    ]

    entry_number = models.CharField(
        max_length=30,
        unique=True,
        db_index=True,
        help_text='Auto-generated on first save.',
    )

    entry_date = models.DateField(default=timezone.localdate, db_index=True)

    period = models.ForeignKey(
        AccountingPeriod,
        on_delete=models.PROTECT,
        related_name='journal_entries',
    )

    financial_year = models.ForeignKey(
        FinancialYear,
        on_delete=models.PROTECT,
        related_name='journal_entries',
    )

    status = models.CharField(
        max_length=10, choices=STATUS, default='DRAFT', db_index=True,
    )

    source_type = models.CharField(
        max_length=20, choices=SOURCE_TYPES, default='MANUAL',
    )

    memo = models.CharField(max_length=255, blank=True)

    external_reference = models.CharField(max_length=100, blank=True)

    reversal_of = models.ForeignKey(
        'self',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='reversals',
    )

    posted_at = models.DateTimeField(null=True, blank=True)
    posted_by = models.CharField(max_length=150, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-entry_date', '-id']
        indexes = [
            models.Index(fields=['entry_date', 'status']),
            models.Index(fields=['source_type', 'external_reference']),
        ]

    def __str__(self):
        return f"{self.entry_number} ({self.status})"

    @property
    def total_debits(self):
        return self.lines.aggregate(
            t=Coalesce(Sum('debit'), Decimal('0.00'))
        )['t']

    @property
    def total_credits(self):
        return self.lines.aggregate(
            t=Coalesce(Sum('credit'), Decimal('0.00'))
        )['t']

    @property
    def is_balanced(self):
        return self.total_debits == self.total_credits

    def save(self, *args, **kwargs):
        if self.pk:
            previous = JournalEntry.objects.get(pk=self.pk)
            if previous.status in ('POSTED', 'REVERSED'):
                allowed = {'status', 'posted_at', 'posted_by', 'updated_at'}
                if kwargs.get('update_fields'):
                    if not set(kwargs['update_fields']).issubset(allowed):
                        raise ValidationError(
                            'Posted journals cannot be edited. Reverse instead.'
                        )
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.status != 'DRAFT':
            raise ValidationError(
                'Only DRAFT journals may be deleted. Reverse posted journals.'
            )
        return super().delete(*args, **kwargs)


class JournalLine(models.Model):
    """
    One side of a double-entry posting. Exactly one of debit/credit is
    non-zero; enforced by a DB check constraint and clean().
    """

    journal_entry = models.ForeignKey(
        JournalEntry,
        on_delete=models.CASCADE,
        related_name='lines',
    )

    account = models.ForeignKey(
        ChartOfAccount,
        on_delete=models.PROTECT,
        related_name='journal_lines',
    )

    debit = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
    )

    credit = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
    )

    description = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ['journal_entry_id', 'id']
        constraints = [
            models.CheckConstraint(
                condition=(
                    (Q(debit__gt=0) & Q(credit=0))
                    | (Q(credit__gt=0) & Q(debit=0))
                ),
                name='journal_line_exactly_one_side_nonzero',
            ),
        ]

    def __str__(self):
        return f"{self.journal_entry.entry_number}: {self.account.account_code} Dr {self.debit} Cr {self.credit}"

    def clean(self):
        if (self.debit and self.credit) or (not self.debit and not self.credit):
            raise ValidationError(
                'A journal line must have exactly one non-zero side (debit or credit).'
            )
        if self.journal_entry_id and self.journal_entry.status != 'DRAFT':
            raise ValidationError(
                'Lines can only be added to DRAFT journals.'
            )


# ============================================================
# ============  OPENING BALANCE + PAYMENT MAP  ===============
# ============================================================

class AccountOpeningBalance(models.Model):
    """
    Stores the opening balance for an account for a given financial year.
    At FY start, an opening journal is posted from these rows (service layer).
    """

    financial_year = models.ForeignKey(
        FinancialYear, on_delete=models.PROTECT, related_name='opening_balances',
    )

    account = models.ForeignKey(
        ChartOfAccount, on_delete=models.PROTECT, related_name='opening_balances',
    )

    debit = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    credit = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))

    is_posted = models.BooleanField(default=False)

    posted_journal = models.ForeignKey(
        JournalEntry, on_delete=models.PROTECT, null=True, blank=True,
        related_name='opening_balance_sources',
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['financial_year', 'account'],
                name='unique_opening_balance_per_account_per_year',
            ),
            models.CheckConstraint(
                condition=(
                    (Q(debit__gt=0) & Q(credit=0))
                    | (Q(credit__gt=0) & Q(debit=0))
                    | (Q(debit=0) & Q(credit=0))
                ),
                name='opening_balance_exactly_one_side',
            ),
        ]

    def __str__(self):
        return f"{self.financial_year.name} - {self.account.account_code}"


class PaymentMethodAccount(models.Model):
    """
    Maps a FeePayment.payment_method to the GL debit account.
    """

    payment_method = models.CharField(
        max_length=20,
        choices=FeePayment.PAYMENT_METHODS,
    )

    financial_year = models.ForeignKey(
        FinancialYear, on_delete=models.PROTECT, null=True, blank=True,
        related_name='payment_method_accounts',
    )

    account = models.ForeignKey(
        ChartOfAccount, on_delete=models.PROTECT,
        related_name='payment_method_mappings',
    )

    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['payment_method', 'financial_year'],
                name='unique_method_account_per_year',
            ),
        ]

    def __str__(self):
        return f"{self.payment_method} -> {self.account.account_code}"


class SystemAccountMapping(models.Model):
    """
    Named GL control accounts required by the posting engine.
    """

    KEY_CHOICES = [
        ('FEES_RECEIVABLE', 'Fees Receivable'),
        ('FEE_INCOME', 'Fee Income'),
        ('DEFERRED_FEE_INCOME', 'Deferred Fee Income'),
        ('STUDENT_CREDIT_LIABILITY', 'Student Credit Liability'),
        ('OPENING_BALANCE_EQUITY', 'Opening Balance Equity'),
        ('CASH', 'Cash on Hand'),
        ('MPESA_CLEARING', 'M-Pesa Clearing'),
        ('BANK', 'Bank'),
        ('CHEQUES_IN_HAND', 'Cheques in Hand'),
        ('RETAINED_EARNINGS', 'Retained Earnings'),
    ]

    key = models.CharField(max_length=40, choices=KEY_CHOICES, unique=True)

    account = models.ForeignKey(
        ChartOfAccount, on_delete=models.PROTECT,
        related_name='system_mappings',
    )

    def __str__(self):
        return f"{self.key} -> {self.account.account_code}"

# ============================================================
# M-PESA INTEGRATION
# ============================================================
class PendingMpesaPayment(models.Model):
    checkout_request_id = models.CharField(max_length=100, unique=True)
    student = models.ForeignKey(Student, on_delete=models.CASCADE)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    phone = models.CharField(max_length=20)
    is_completed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Pending: {self.student.admission_number} - {self.amount}"