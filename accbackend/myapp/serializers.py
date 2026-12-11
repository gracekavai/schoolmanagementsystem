# ============================================================
# UMOJA SENIOR SCHOOL — SERIALIZERS
# ============================================================
# Read-only for financial records. Writes go through the API views
# (which call services.py), not through serializer .create()/.update().
# ============================================================

from decimal import Decimal

from rest_framework import serializers

from .models import (
    AccountingPeriod,
    ChartOfAccount,
    FeeCharge,
    FeePayment,
    FeeStructure,
    FinancialYear,
    JournalEntry,
    JournalLine,
    SchoolClass,
    Student,
    SystemAccountMapping,
    PaymentMethodAccount,
)


# ------------------------------------------------------------
# Core school entities
# ------------------------------------------------------------

class SchoolClassSerializer(serializers.ModelSerializer):
    class Meta:
        model = SchoolClass
        fields = ('id', 'grade', 'stream')


class StudentSerializer(serializers.ModelSerializer):
    school_class_name = serializers.CharField(
        source='school_class.__str__', read_only=True,
    )
    subject_enrolment_ids = serializers.SerializerMethodField()
    balance = serializers.DecimalField(
        max_digits=14, decimal_places=2, read_only=True,
    )

    class Meta:
        model = Student
        fields = (
            'id', 'admission_number', 'first_name', 'middle_name',
            'last_name', 'school_class', 'school_class_name',
            'subject_enrolment_ids',
            'admission_date', 'opening_balance', 'balance',
            'is_active', 'created_at', 'updated_at',
        )
        read_only_fields = ('created_at', 'updated_at')

    def get_subject_enrolment_ids(self, obj):
        return [
            enrolment.grade_subject_id
            for enrolment in obj.subject_enrolments.all()
        ]


class FeeStructureSerializer(serializers.ModelSerializer):
    class Meta:
        model = FeeStructure
        fields = ('id', 'grade', 'academic_year', 'amount', 'created_at')
        read_only_fields = ('created_at',)


# ------------------------------------------------------------
# Fee charge / payment (read-only via API; writes via services)
# ------------------------------------------------------------

class FeeChargeSerializer(serializers.ModelSerializer):
    student_name = serializers.CharField(
        source='student.__str__', read_only=True,
    )
    journal_entry_number = serializers.CharField(
        source='journal_entry.entry_number', read_only=True, allow_null=True,
    )

    class Meta:
        model = FeeCharge
        fields = (
            'id', 'student', 'student_name', 'fee_structure',
            'description', 'amount', 'charge_date',
            'posting_status', 'journal_entry', 'journal_entry_number',
            'reversed_by_journal', 'recognized_date', 'created_at',
        )
        read_only_fields = fields


class FeePaymentSerializer(serializers.ModelSerializer):
    student_name = serializers.CharField(
        source='student.__str__', read_only=True,
    )
    journal_entry_number = serializers.CharField(
        source='journal_entry.entry_number', read_only=True, allow_null=True,
    )

    class Meta:
        model = FeePayment
        fields = (
            'id', 'student', 'student_name', 'receipt_number',
            'amount', 'payment_method', 'transaction_reference',
            'payment_date', 'description', 'posting_status',
            'journal_entry', 'journal_entry_number',
            'reversed_by_journal', 'created_at',
        )
        read_only_fields = fields


# ------------------------------------------------------------
# Write serializers (validated, no direct save; view calls service)
# ------------------------------------------------------------

class CreateFeeChargeSerializer(serializers.Serializer):
    student = serializers.PrimaryKeyRelatedField(
        queryset=Student.objects.filter(is_active=True),
    )
    description = serializers.CharField(max_length=200)
    amount = serializers.DecimalField(
        max_digits=12, decimal_places=2, min_value=Decimal('0.01'),
    )
    charge_date = serializers.DateField()
    fee_structure = serializers.PrimaryKeyRelatedField(
        queryset=FeeStructure.objects.all(), required=False, allow_null=True,
    )


class CreateFeePaymentSerializer(serializers.Serializer):
    student = serializers.PrimaryKeyRelatedField(
        queryset=Student.objects.filter(is_active=True),
    )
    amount = serializers.DecimalField(
        max_digits=12, decimal_places=2, min_value=Decimal('0.01'),
    )
    payment_method = serializers.ChoiceField(
        choices=[c[0] for c in FeePayment.PAYMENT_METHODS],
    )
    transaction_reference = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default='',
    )
    payment_date = serializers.DateField()
    description = serializers.CharField(
        max_length=200, required=False, allow_blank=True, default='',
    )
    # Caller may supply the receipt number; if blank, service will not
    # auto-number it (that is a separate concern; add if you want auto).
    receipt_number = serializers.CharField(
        max_length=50, required=False, allow_blank=True, allow_null=True,
    )


# ------------------------------------------------------------
# Journal (read-only)
# ------------------------------------------------------------

class JournalLineSerializer(serializers.ModelSerializer):
    account_code = serializers.CharField(
        source='account.account_code', read_only=True,
    )
    account_name = serializers.CharField(
        source='account.account_name', read_only=True,
    )

    class Meta:
        model = JournalLine
        fields = (
            'id', 'account', 'account_code', 'account_name',
            'debit', 'credit', 'description',
        )
        read_only_fields = fields


class JournalEntrySerializer(serializers.ModelSerializer):
    period_name = serializers.CharField(
        source='period.name', read_only=True,
    )
    financial_year_name = serializers.CharField(
        source='financial_year.name', read_only=True,
    )
    lines = JournalLineSerializer(many=True, read_only=True)
    total_debits = serializers.DecimalField(
        max_digits=14, decimal_places=2, read_only=True,
    )
    total_credits = serializers.DecimalField(
        max_digits=14, decimal_places=2, read_only=True,
    )
    reversal_of_entry = serializers.CharField(
        source='reversal_of.entry_number', read_only=True, allow_null=True,
    )

    class Meta:
        model = JournalEntry
        fields = (
            'id', 'entry_number', 'entry_date',
            'period', 'period_name', 'financial_year', 'financial_year_name',
            'status', 'source_type', 'memo', 'external_reference',
            'reversal_of', 'reversal_of_entry',
            'posted_at', 'posted_by',
            'lines', 'total_debits', 'total_credits',
            'created_at', 'updated_at',
        )
        read_only_fields = fields


# ------------------------------------------------------------
# Chart of accounts, FY, periods, system config
# ------------------------------------------------------------

class ChartOfAccountSerializer(serializers.ModelSerializer):
    normal_balance = serializers.CharField(read_only=True)

    class Meta:
        model = ChartOfAccount
        fields = (
            'id', 'account_code', 'account_name', 'account_type',
            'description', 'parent_account', 'is_active',
            'normal_balance', 'created_at', 'updated_at',
        )
        read_only_fields = ('created_at', 'updated_at')


class FinancialYearSerializer(serializers.ModelSerializer):
    class Meta:
        model = FinancialYear
        fields = (
            'id', 'name', 'start_date', 'end_date',
            'is_active', 'is_closed', 'created_at', 'updated_at',
        )
        read_only_fields = ('created_at', 'updated_at')


class AccountingPeriodSerializer(serializers.ModelSerializer):
    financial_year_name = serializers.CharField(
        source='financial_year.name', read_only=True,
    )

    class Meta:
        model = AccountingPeriod
        fields = (
            'id', 'financial_year', 'financial_year_name', 'name',
            'start_date', 'end_date', 'status', 'closed_at', 'created_at',
        )
        read_only_fields = ('closed_at', 'created_at')


class SystemAccountMappingSerializer(serializers.ModelSerializer):
    account_code = serializers.CharField(
        source='account.account_code', read_only=True,
    )
    account_name = serializers.CharField(
        source='account.account_name', read_only=True,
    )

    class Meta:
        model = SystemAccountMapping
        fields = ('id', 'key', 'account', 'account_code', 'account_name')


class PaymentMethodAccountSerializer(serializers.ModelSerializer):
    account_code = serializers.CharField(
        source='account.account_code', read_only=True,
    )

    class Meta:
        model = PaymentMethodAccount
        fields = (
            'id', 'payment_method', 'financial_year',
            'account', 'account_code', 'is_active',
        )


class CashTransferSerializer(serializers.Serializer):
    source_account = serializers.PrimaryKeyRelatedField(
        queryset=ChartOfAccount.objects.filter(is_active=True),
    )
    destination_account = serializers.PrimaryKeyRelatedField(
        queryset=ChartOfAccount.objects.filter(is_active=True),
    )
    amount = serializers.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal('0.01'),
    )
    transfer_date = serializers.DateField()
    memo = serializers.CharField(max_length=255)
    external_reference = serializers.CharField(
        max_length=100,
        required=False,
        allow_blank=True,
    )

    def validate(self, attrs):
        source = attrs['source_account']
        destination = attrs['destination_account']
        if source.pk == destination.pk:
            raise serializers.ValidationError(
                {'destination_account': 'Choose a different destination account.'}
            )
        for field, account in (
            ('source_account', source),
            ('destination_account', destination),
        ):
            if account.account_type != 'ASSET':
                raise serializers.ValidationError({
                    field: 'Cash transfers can only use asset accounts.'
                })

        mapped_account_ids = set(PaymentMethodAccount.objects.filter(
            is_active=True,
            account_id__in=(source.pk, destination.pk),
        ).values_list('account_id', flat=True))
        if source.pk not in mapped_account_ids:
            raise serializers.ValidationError({
                'source_account': 'Map this cash/bank account to an active payment method first.'
            })
        if destination.pk not in mapped_account_ids:
            raise serializers.ValidationError({
                'destination_account': 'Map this cash/bank account to an active payment method first.'
            })
        return attrs