# ============================================================
# Seed the chart of accounts, system mappings and payment
# method mappings. Safe to run multiple times (idempotent).
# Usage:  python manage.py seed_accounting
# ============================================================

from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from myapp.models import (
    ChartOfAccount,
    PaymentMethodAccount,
    SystemAccountMapping,
)


ACCOUNTS = [
    # code, name, type, parent_code
    ('1000', 'Cash on Hand',            'ASSET',     None),
    ('1010', 'M-Pesa Clearing',         'ASSET',     None),
    ('1020', 'Bank',                    'ASSET',     None),
    ('1025', 'Cheques in Hand',         'ASSET',     None),
    ('1100', 'Fees Receivable',         'ASSET',     None),
    ('1200', 'Allowance for Doubtful Debts', 'ASSET', None),

    ('2100', 'Deferred Fee Income',     'LIABILITY', None),
    ('2200', 'Student Credit Liability','LIABILITY', None),

    ('3000', 'Opening Balance Equity',  'EQUITY',    None),
    ('3100', 'Retained Earnings',       'EQUITY',    None),

    ('4000', 'Fee Income',              'INCOME',    None),
    ('4100', 'Other Income',            'INCOME',    None),

    ('5000', 'Salaries and Wages',      'EXPENSE',   None),
    ('5100', 'Utilities',               'EXPENSE',   None),
    ('5200', 'Repairs and Maintenance', 'EXPENSE',   None),
    ('5300', 'Bad Debts Expense',       'EXPENSE',   None),
]


SYSTEM_MAP = [
    ('FEES_RECEIVABLE',         '1100'),
    ('FEE_INCOME',              '4000'),
    ('DEFERRED_FEE_INCOME',     '2100'),
    ('STUDENT_CREDIT_LIABILITY','2200'),
    ('OPENING_BALANCE_EQUITY',  '3000'),
    ('CASH',                    '1000'),
    ('MPESA_CLEARING',          '1010'),
    ('BANK',                    '1020'),
    ('CHEQUES_IN_HAND',         '1025'),
]


PAYMENT_MAP = [
    ('CASH',   '1000'),
    ('MPESA',  '1010'),
    ('BANK',   '1020'),
    ('CHEQUE', '1025'),
    ('OTHER',  '1000'),
]


class Command(BaseCommand):
    help = 'Seed chart of accounts, system mappings and payment method mappings.'

    @transaction.atomic
    def handle(self, *args, **options):
        # 1. Accounts (create parents first; ACCOUNTS is already ordered)
        created_accounts = 0
        for code, name, atype, parent_code in ACCOUNTS:
            parent = None
            if parent_code:
                parent = ChartOfAccount.objects.filter(account_code=parent_code).first()
            obj, created = ChartOfAccount.objects.get_or_create(
                account_code=code,
                defaults={
                    'account_name': name,
                    'account_type': atype,
                    'parent_account': parent,
                    'is_active': True,
                },
            )
            if created:
                created_accounts += 1
        self.stdout.write(f'Accounts created: {created_accounts}')

        # 2. System mappings
        created_maps = 0
        for key, code in SYSTEM_MAP:
            acc = ChartOfAccount.objects.get(account_code=code)
            _, created = SystemAccountMapping.objects.get_or_create(
                key=key, defaults={'account': acc},
            )
            if created:
                created_maps += 1
        self.stdout.write(f'System mappings created: {created_maps}')

        # 3. Payment method mappings (year-agnostic → financial_year=None)
        created_pm = 0
        for method, code in PAYMENT_MAP:
            acc = ChartOfAccount.objects.get(account_code=code)
            _, created = PaymentMethodAccount.objects.get_or_create(
                payment_method=method,
                financial_year=None,
                defaults={'account': acc, 'is_active': True},
            )
            if created:
                created_pm += 1
        self.stdout.write(f'Payment method mappings created: {created_pm}')

        self.stdout.write(self.style.SUCCESS('Accounting seed complete.'))