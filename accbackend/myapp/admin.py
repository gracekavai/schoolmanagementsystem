# ============================================================
# UMOJA SENIOR SCHOOL — ADMIN (LOCKED DOWN)
# ============================================================
# Posted financial records are READ-ONLY in admin.
# Posting and reversing go through services.py, never direct save.
# Bulk delete is disabled for FeeCharge, FeePayment, JournalEntry.
# ============================================================

from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.utils.html import format_html

from . import services
from .models import (
    SchoolClass,
    Student,
    FeeStructure,
    FeeCharge,
    FeePayment,
    ChartOfAccount,
    FinancialYear,
    AccountingPeriod,
    JournalEntry,
    JournalLine,
    AccountOpeningBalance,
    PaymentMethodAccount,
    SystemAccountMapping,
)


# ==========================================
# INLINES
# ==========================================

class FeeChargeInline(admin.TabularInline):
    model = FeeCharge
    extra = 0
    fields = (
        'description',
        'amount',
        'fee_structure',
        'charge_date',
        'posting_status',
    )
    readonly_fields = ('posting_status',)
    # No delete on inline — posting via service only
    can_delete = False


class FeePaymentInline(admin.TabularInline):
    model = FeePayment
    extra = 0
    fields = (
        'receipt_number',
        'amount',
        'payment_method',
        'transaction_reference',
        'payment_date',
        'posting_status',
    )
    readonly_fields = ('posting_status',)
    can_delete = False


class AccountingPeriodInline(admin.TabularInline):
    model = AccountingPeriod
    extra = 0
    fields = ('name', 'start_date', 'end_date', 'status', 'closed_at')
    readonly_fields = ('closed_at',)


class JournalLineInline(admin.TabularInline):
    model = JournalLine
    extra = 0
    can_delete = False
    fields = ('account', 'debit', 'credit', 'description')
    readonly_fields = ('account', 'debit', 'credit', 'description')


# ==========================================
# SCHOOL CLASS
# ==========================================

@admin.register(SchoolClass)
class SchoolClassAdmin(admin.ModelAdmin):
    list_display = ('grade', 'stream', 'student_count')
    search_fields = ('grade', 'stream')
    ordering = ('grade', 'stream')

    def student_count(self, obj):
        return obj.students.count()
    student_count.short_description = 'Total Students'


# ==========================================
# STUDENT
# ==========================================

@admin.register(Student)
class StudentAdmin(admin.ModelAdmin):
    list_display = (
        'admission_number', 'first_name', 'last_name', 'school_class',
        'opening_balance', 'current_balance', 'is_active',
    )
    list_filter = ('school_class', 'is_active', 'admission_date')
    search_fields = ('admission_number', 'first_name', 'middle_name', 'last_name')
    readonly_fields = ('created_at', 'updated_at', 'current_balance')
    inlines = [FeeChargeInline, FeePaymentInline]

    fieldsets = (
        ('Student Information', {
            'fields': (
                'admission_number', 'first_name', 'middle_name', 'last_name',
                'school_class', 'admission_date', 'is_active',
            )
        }),
        ('Financial Information', {
            'fields': ('opening_balance', 'current_balance')
        }),
        ('System Information', {
            'fields': ('created_at', 'updated_at')
        }),
    )

    def current_balance(self, obj):
        return obj.balance
    current_balance.short_description = 'Current Fee Balance'


# ==========================================
# FEE STRUCTURE
# ==========================================

@admin.register(FeeStructure)
class FeeStructureAdmin(admin.ModelAdmin):
    list_display = ('grade', 'academic_year', 'amount')
    list_filter = ('grade', 'academic_year')
    ordering = ('academic_year', 'grade')


# ==========================================
# FEE CHARGE  (locked after posting)
# ==========================================

@admin.register(FeeCharge)
class FeeChargeAdmin(admin.ModelAdmin):
    list_display = (
        'student', 'description', 'amount', 'charge_date',
        'posting_status', 'journal_link',
    )
    list_filter = ('charge_date', 'fee_structure', 'posting_status')
    search_fields = (
        'student__admission_number', 'student__first_name',
        'student__last_name', 'description',
    )
    readonly_fields = (
        'posting_status', 'journal_entry', 'reversed_by_journal',
        'recognized_date', 'created_at', 'journal_link',
    )
    actions = ['post_to_gl', 'reverse_posting']

    def journal_link(self, obj):
        if obj.journal_entry_id:
            return format_html(
                '<a href="/admin/myapp/journalentry/{}/change/">{}</a>',
                obj.journal_entry_id, obj.journal_entry.entry_number,
            )
        return '—'
    journal_link.short_description = 'Journal'

    def get_readonly_fields(self, request, obj=None):
        # Once posted, the money fields become read-only.
        if obj and obj.posting_status != 'DRAFT':
            return self.readonly_fields + (
                'student', 'fee_structure', 'description', 'amount', 'charge_date',
            )
        return self.readonly_fields

    def has_delete_permission(self, request, obj=None):
        # Admin bulk-delete and per-row delete both blocked if any row is posted.
        if obj and obj.posting_status != 'DRAFT':
            return False
        return super().has_delete_permission(request, obj)

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop('delete_selected', None)
        return actions

    @admin.action(description='Post selected charges to GL')
    def post_to_gl(self, request, queryset):
        posted, failed = 0, 0
        for charge in queryset:
            try:
                services.post_fee_charge(
                    fee_charge_id=charge.pk,
                    posted_by=request.user.get_username(),
                )
                posted += 1
            except ValidationError as exc:
                failed += 1
                self.message_user(
                    request,
                    f'{charge.pk}: {exc}',
                    level=messages.ERROR,
                )
        if posted:
            self.message_user(
                request, f'Posted {posted} charge(s) to the GL.',
                level=messages.SUCCESS,
            )

    @admin.action(description='Reverse selected POSTED charges')
    def reverse_posting(self, request, queryset):
        reversed_count, failed = 0, 0
        for charge in queryset:
            if charge.posting_status != 'POSTED' or not charge.journal_entry_id:
                failed += 1
                self.message_user(
                    request,
                    f'{charge.pk}: not posted, cannot reverse.',
                    level=messages.WARNING,
                )
                continue
            try:
                services.reverse_journal(
                    journal_entry_id=charge.journal_entry_id,
                    reason='Reversed from admin',
                    posted_by=request.user.get_username(),
                )
                reversed_count += 1
            except ValidationError as exc:
                failed += 1
                self.message_user(
                    request, f'{charge.pk}: {exc}',
                    level=messages.ERROR,
                )
        if reversed_count:
            self.message_user(
                request, f'Reversed {reversed_count} charge(s).',
                level=messages.SUCCESS,
            )


# ==========================================
# FEE PAYMENT  (locked after posting)
# ==========================================

@admin.register(FeePayment)
class FeePaymentAdmin(admin.ModelAdmin):
    list_display = (
        'receipt_number', 'student', 'amount', 'payment_method',
        'payment_date', 'posting_status', 'journal_link',
    )
    list_filter = ('payment_method', 'payment_date', 'posting_status')
    search_fields = (
        'receipt_number', 'student__admission_number',
        'student__first_name', 'student__last_name',
        'transaction_reference',
    )
    readonly_fields = (
        'posting_status', 'journal_entry', 'reversed_by_journal',
        'idempotency_key', 'created_at', 'journal_link',
    )
    actions = ['post_to_gl', 'reverse_posting']

    def journal_link(self, obj):
        if obj.journal_entry_id:
            return format_html(
                '<a href="/admin/myapp/journalentry/{}/change/">{}</a>',
                obj.journal_entry_id, obj.journal_entry.entry_number,
            )
        return '—'
    journal_link.short_description = 'Journal'

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.posting_status != 'DRAFT':
            return self.readonly_fields + (
                'student', 'receipt_number', 'amount', 'payment_method',
                'transaction_reference', 'payment_date', 'description',
            )
        return self.readonly_fields

    def has_delete_permission(self, request, obj=None):
        if obj and obj.posting_status != 'DRAFT':
            return False
        return super().has_delete_permission(request, obj)

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop('delete_selected', None)
        return actions

    @admin.action(description='Post selected payments to GL')
    def post_to_gl(self, request, queryset):
        posted, failed = 0, 0
        for payment in queryset:
            try:
                services.post_fee_payment(
                    fee_payment_id=payment.pk,
                    posted_by=request.user.get_username(),
                )
                posted += 1
            except ValidationError as exc:
                failed += 1
                self.message_user(
                    request, f'{payment.pk}: {exc}', level=messages.ERROR,
                )
        if posted:
            self.message_user(
                request, f'Posted {posted} payment(s) to the GL.',
                level=messages.SUCCESS,
            )

    @admin.action(description='Reverse selected POSTED payments')
    def reverse_posting(self, request, queryset):
        reversed_count = 0
        for payment in queryset:
            if payment.posting_status != 'POSTED' or not payment.journal_entry_id:
                self.message_user(
                    request,
                    f'{payment.pk}: not posted, cannot reverse.',
                    level=messages.WARNING,
                )
                continue
            try:
                services.reverse_journal(
                    journal_entry_id=payment.journal_entry_id,
                    reason='Reversed from admin',
                    posted_by=request.user.get_username(),
                )
                reversed_count += 1
            except ValidationError as exc:
                self.message_user(
                    request, f'{payment.pk}: {exc}', level=messages.ERROR,
                )
        if reversed_count:
            self.message_user(
                request, f'Reversed {reversed_count} payment(s).',
                level=messages.SUCCESS,
            )


# ==========================================
# CHART OF ACCOUNTS
# ==========================================

@admin.register(ChartOfAccount)
class ChartOfAccountAdmin(admin.ModelAdmin):
    list_display = (
        'account_code', 'account_name', 'account_type',
        'parent_account', 'is_active', 'created_at',
    )
    list_filter = ('account_type', 'is_active')
    search_fields = ('account_code', 'account_name', 'description')
    list_editable = ('is_active',)
    readonly_fields = ('created_at', 'updated_at')
    ordering = ('account_code',)

    fieldsets = (
        ('Account Information', {
            'fields': (
                'account_code', 'account_name', 'account_type',
                'parent_account', 'description',
            )
        }),
        ('Account Status', {'fields': ('is_active',)}),
        ('System Information', {'fields': ('created_at', 'updated_at')}),
    )

    def has_delete_permission(self, request, obj=None):
        # Block delete for any account that has journal lines.
        if obj and obj.journal_lines.exists():
            return False
        return super().has_delete_permission(request, obj)


# ==========================================
# FINANCIAL YEAR
# ==========================================

@admin.register(FinancialYear)
class FinancialYearAdmin(admin.ModelAdmin):
    list_display = ('name', 'start_date', 'end_date', 'is_active', 'is_closed')
    list_filter = ('is_active', 'is_closed')
    search_fields = ('name',)
    readonly_fields = ('created_at', 'updated_at')
    inlines = [AccountingPeriodInline]
    ordering = ('-start_date',)

    fieldsets = (
        ('Financial Year Information', {
            'fields': ('name', 'start_date', 'end_date')
        }),
        ('Financial Year Status', {
            'fields': ('is_active', 'is_closed')
        }),
        ('System Information', {
            'fields': ('created_at', 'updated_at')
        }),
    )

    def has_delete_permission(self, request, obj=None):
        # Years with any journals cannot be deleted.
        if obj and obj.journal_entries.exists():
            return False
        return super().has_delete_permission(request, obj)


# ==========================================
# ACCOUNTING PERIOD
# ==========================================

@admin.register(AccountingPeriod)
class AccountingPeriodAdmin(admin.ModelAdmin):
    list_display = (
        'name', 'financial_year', 'start_date', 'end_date',
        'status', 'closed_at',
    )
    list_filter = ('status', 'financial_year')
    search_fields = ('name', 'financial_year__name')
    readonly_fields = ('closed_at', 'created_at')
    ordering = ('-start_date',)

    fieldsets = (
        ('Accounting Period Information', {
            'fields': ('financial_year', 'name', 'start_date', 'end_date')
        }),
        ('Period Status', {
            'fields': ('status', 'closed_at')
        }),
        ('System Information', {
            'fields': ('created_at',)
        }),
    )

    def has_delete_permission(self, request, obj=None):
        if obj and obj.journal_entries.exists():
            return False
        return super().has_delete_permission(request, obj)


# ==========================================
# JOURNAL ENTRY  (fully read-only after posting)
# ==========================================

@admin.register(JournalEntry)
class JournalEntryAdmin(admin.ModelAdmin):
    list_display = (
        'entry_number', 'entry_date', 'period', 'source_type',
        'status', 'total_debits', 'total_credits', 'is_balanced_flag',
        'reversal_of', 'posted_by',
    )
    list_filter = ('status', 'source_type', 'entry_date', 'financial_year')
    search_fields = ('entry_number', 'memo', 'external_reference')
    readonly_fields = (
        'entry_number', 'entry_date', 'period', 'financial_year',
        'status', 'source_type', 'memo', 'external_reference',
        'reversal_of', 'posted_at', 'posted_by',
        'created_at', 'updated_at',
        'total_debits', 'total_credits',
    )
    inlines = [JournalLineInline]
    ordering = ('-entry_date', '-id')
    actions = ['reverse_selected']

    def total_debits(self, obj):
        return obj.total_debits
    total_debits.short_description = 'Debits'

    def total_credits(self, obj):
        return obj.total_credits
    total_credits.short_description = 'Credits'

    def is_balanced_flag(self, obj):
        return '✓' if obj.is_balanced else '✗'
    is_balanced_flag.short_description = 'Balanced'

    # No add: journals are created by the service, never by hand.
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        # Never allow editing of an existing entry.
        return False

    def has_delete_permission(self, request, obj=None):
        if obj and obj.status != 'DRAFT':
            return False
        return super().has_delete_permission(request, obj)

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop('delete_selected', None)
        return actions

    @admin.action(description='Reverse selected POSTED journals')
    def reverse_selected(self, request, queryset):
        reversed_count = 0
        for entry in queryset:
            if entry.status != 'POSTED':
                self.message_user(
                    request,
                    f'{entry.entry_number}: only POSTED journals can be reversed.',
                    level=messages.WARNING,
                )
                continue
            try:
                services.reverse_journal(
                    journal_entry_id=entry.pk,
                    reason='Reversed from admin',
                    posted_by=request.user.get_username(),
                )
                reversed_count += 1
            except ValidationError as exc:
                self.message_user(
                    request, f'{entry.entry_number}: {exc}',
                    level=messages.ERROR,
                )
        if reversed_count:
            self.message_user(
                request, f'Reversed {reversed_count} journal(s).',
                level=messages.SUCCESS,
            )


# ==========================================
# JOURNAL LINE  (read-only always)
# ==========================================

@admin.register(JournalLine)
class JournalLineAdmin(admin.ModelAdmin):
    list_display = (
        'journal_entry', 'account', 'debit', 'credit', 'description',
    )
    list_filter = ('account',)
    search_fields = (
        'journal_entry__entry_number', 'account__account_code',
        'account__account_name', 'description',
    )
    readonly_fields = (
        'journal_entry', 'account', 'debit', 'credit', 'description',
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


# ==========================================
# ACCOUNT OPENING BALANCE
# ==========================================

@admin.register(AccountOpeningBalance)
class AccountOpeningBalanceAdmin(admin.ModelAdmin):
    list_display = (
        'financial_year', 'account', 'debit', 'credit',
        'is_posted', 'posted_journal',
    )
    list_filter = ('financial_year', 'is_posted')
    search_fields = ('account__account_code', 'account__account_name')

    def has_change_permission(self, request, obj=None):
        if obj and obj.is_posted:
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        if obj and obj.is_posted:
            return False
        return super().has_delete_permission(request, obj)


# ==========================================
# PAYMENT METHOD ACCOUNT + SYSTEM MAPPING
# ==========================================

@admin.register(PaymentMethodAccount)
class PaymentMethodAccountAdmin(admin.ModelAdmin):
    list_display = ('payment_method', 'financial_year', 'account', 'is_active')
    list_filter = ('payment_method', 'is_active', 'financial_year')


@admin.register(SystemAccountMapping)
class SystemAccountMappingAdmin(admin.ModelAdmin):
    list_display = ('key', 'account')
    search_fields = ('key', 'account__account_code', 'account__account_name')

    def has_delete_permission(self, request, obj=None):
        # Once the posting engine has ever run, do not allow removing mappings.
        if obj and JournalLine.objects.exists():
            return False
        return super().has_delete_permission(request, obj)