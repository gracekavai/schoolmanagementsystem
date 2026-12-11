# ============================================================
# UMOJA SENIOR SCHOOL — Complete Test Suite
# ============================================================

from datetime import date, timedelta
from decimal import Decimal
import json
import unittest.mock
from types import SimpleNamespace

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import resolve
from django.contrib.auth.models import User as _User
from rest_framework.test import APIRequestFactory, APITestCase

from myapp.models import (
    AccountingPeriod,
    ChartOfAccount,
    FeeCharge,
    FeePayment,
    FinancialYear,
    JournalEntry,
    JournalLine,
    PaymentMethodAccount,
    PendingMpesaPayment,
    SchoolClass,
    Student,
    SystemAccountMapping,
)
from myapp import reports, services
from myapp.permissions import IsBursarOrReadOnly
from profiles.models import UserProfile as _UserProfile

from academics.models import (
    Grade, Subject, GradeSubject, AssessmentType, 
    AcademicTerm, Assessment, Mark, GradeScale
)
from academics.services import compute_term_result

D = Decimal


class ApiURLConfigurationTests(SimpleTestCase):
    def test_api_endpoints_are_registered(self):
        expected_routes = {
            '/api/auth/login/': 'auth-login',
            '/api/portal/me/': 'portal-me',
            '/api/inventory/items/': 'items-list',
            '/api/activities/': 'activities-list',
            '/api/activities/advances/': 'imprest-advances-list',
            '/api/mpesa/pay/': 'mpesa-pay',
            '/api/cash-transfers/': 'cash-transfer',
        }

        for route, expected_name in expected_routes.items():
            with self.subTest(route=route):
                self.assertEqual(resolve(route).url_name, expected_name)


class StudentAdmissionApiTests(APITestCase):
    def test_admitting_student_creates_a_linked_student_login(self):
        school_class = SchoolClass.objects.create(grade='10', stream='Admission test')
        user = _User.objects.create_user(
            username='admissions-test-bursar',
            password='test-password',
        )
        profile = _UserProfile.objects.get(user=user)
        profile.role = 'BURSAR'
        profile.save(update_fields=['role'])
        user = _User.objects.get(pk=user.pk)
        request = APIRequestFactory().post('/api/students/')
        request.user = user
        self.assertTrue(IsBursarOrReadOnly().has_permission(request, None))
        self.client.force_authenticate(user=user)

        payload = {
            'admission_number': 'test-admission-001',
            'first_name': 'Sample',
            'middle_name': '',
            'last_name': 'Learner',
            'school_class': school_class.pk,
            'admission_date': '2026-12-09',
            'opening_balance': '0.00',
            'is_active': True,
        }
        response = self.client.post('/api/students/', payload, format='json')

        self.assertEqual(response.status_code, 201, response.data)
        student = Student.objects.get(admission_number=payload['admission_number'])
        student_profile = _UserProfile.objects.get(student=student)
        self.assertEqual(student_profile.role, 'STUDENT')
        self.assertTrue(student_profile.user.check_password(payload['admission_number']))


class CashTransferApiTests(APITestCase):
    def setUp(self):
        self.cash = ChartOfAccount.objects.create(
            account_code='1000',
            account_name='Cash on Hand',
            account_type='ASSET',
        )
        self.bank = ChartOfAccount.objects.create(
            account_code='1010',
            account_name='Operating Bank',
            account_type='ASSET',
        )
        self.expense = ChartOfAccount.objects.create(
            account_code='5000',
            account_name='School Expense',
            account_type='EXPENSE',
        )
        self.financial_year = FinancialYear.objects.create(
            name='Transfer FY 2026',
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            is_active=True,
        )
        self.period = AccountingPeriod.objects.create(
            financial_year=self.financial_year,
            name='January 2026',
            start_date=date(2026, 1, 1),
            end_date=date(2026, 1, 31),
            status='OPEN',
        )
        for method, account in (('CASH', self.cash), ('BANK', self.bank)):
            PaymentMethodAccount.objects.create(
                payment_method=method,
                financial_year=None,
                account=account,
                is_active=True,
            )
        self.bursar = _User.objects.create_user(
            username='cash-transfer-bursar',
            password='test-password',
        )
        profile = _UserProfile.objects.get(user=self.bursar)
        profile.role = 'BURSAR'
        profile.save(update_fields=('role', 'updated_at'))
        self.client.force_login(self.bursar)

    def _transfer(self, source, destination, amount, reference):
        return self.client.post(
            '/api/cash-transfers/',
            {
                'source_account': source.pk,
                'destination_account': destination.pk,
                'amount': amount,
                'transfer_date': '2026-01-15',
                'memo': 'Move funds between cash accounts',
                'external_reference': reference,
            },
            format='json',
        )

    def test_both_transfer_directions_post_journals_and_appear_in_cashbook(self):
        cash_to_bank = self._transfer(self.cash, self.bank, '2000.00', 'DEP-001')
        bank_to_cash = self._transfer(self.bank, self.cash, '300.00', 'WDL-001')

        self.assertEqual(cash_to_bank.status_code, 201, cash_to_bank.data)
        self.assertEqual(bank_to_cash.status_code, 201, bank_to_cash.data)
        self.assertEqual(JournalEntry.objects.filter(source_type='CASH_TRANSFER').count(), 2)

        entry = JournalEntry.objects.get(external_reference='DEP-001')
        lines = {line.account_id: line for line in entry.lines.all()}
        self.assertEqual(lines[self.bank.pk].debit, Decimal('2000.00'))
        self.assertEqual(lines[self.cash.pk].credit, Decimal('2000.00'))
        self.assertEqual(entry.total_debits, entry.total_credits)

        cashbook = self.client.get(
            '/api/reports/cashbook/?start=2026-01-01&end=2026-01-31'
        )
        self.assertEqual(cashbook.status_code, 200, cashbook.data)
        self.assertEqual(cashbook.data['total_in'], '2300.00')
        self.assertEqual(cashbook.data['total_out'], '2300.00')
        self.assertEqual(len(cashbook.data['rows']), 4)
        movement_by_account = {}
        for row in cashbook.data['rows']:
            movement = movement_by_account.setdefault(
                row['account'],
                {'receipt_in': Decimal('0.00'), 'payment_out': Decimal('0.00')},
            )
            movement['receipt_in'] += Decimal(row['receipt_in'])
            movement['payment_out'] += Decimal(row['payment_out'])
        self.assertEqual(movement_by_account, {
            '1000': {'receipt_in': Decimal('300.00'), 'payment_out': Decimal('2000.00')},
            '1010': {'receipt_in': Decimal('2000.00'), 'payment_out': Decimal('300.00')},
        })

    def test_transfer_rejects_same_account_and_non_cash_or_bank_account(self):
        same_account = self._transfer(self.cash, self.cash, '100.00', 'SAME-001')
        non_cash_destination = self._transfer(self.cash, self.expense, '100.00', 'BAD-001')

        self.assertEqual(same_account.status_code, 400)
        self.assertEqual(non_cash_destination.status_code, 400)
        self.assertEqual(JournalEntry.objects.count(), 0)

    def test_transfer_rejects_a_closed_accounting_period(self):
        self.period.status = 'CLOSED'
        self.period.save(update_fields=('status',))

        response = self._transfer(self.cash, self.bank, '100.00', 'CLOSED-001')

        self.assertEqual(response.status_code, 400)
        self.assertEqual(JournalEntry.objects.count(), 0)


class AccountingBaseTestCase(TestCase):
    """Shared fixtures: CoA, mappings, FY, period, class, student."""

    @classmethod
    def setUpTestData(cls):
        cls.cash = ChartOfAccount.objects.create(
            account_code='1000', account_name='Cash', account_type='ASSET')
        cls.mpesa = ChartOfAccount.objects.create(
            account_code='1010', account_name='M-Pesa', account_type='ASSET')
        cls.bank = ChartOfAccount.objects.create(
            account_code='1020', account_name='Bank', account_type='ASSET')
        cls.receivable = ChartOfAccount.objects.create(
            account_code='1100', account_name='Fees Receivable', account_type='ASSET')
        cls.deferred = ChartOfAccount.objects.create(
            account_code='2100', account_name='Deferred Fee Income', account_type='LIABILITY')
        cls.credit_liab = ChartOfAccount.objects.create(
            account_code='2200', account_name='Student Credit Liability', account_type='LIABILITY')
        cls.equity = ChartOfAccount.objects.create(
            account_code='3000', account_name='Opening Balance Equity', account_type='EQUITY')
        cls.income = ChartOfAccount.objects.create(
            account_code='4000', account_name='Fee Income', account_type='INCOME')

        for key, acc in [
            ('FEES_RECEIVABLE', cls.receivable),
            ('FEE_INCOME', cls.income),
            ('DEFERRED_FEE_INCOME', cls.deferred),
            ('STUDENT_CREDIT_LIABILITY', cls.credit_liab),
            ('OPENING_BALANCE_EQUITY', cls.equity),
            ('CASH', cls.cash),
            ('MPESA_CLEARING', cls.mpesa),
            ('BANK', cls.bank),
        ]:
            SystemAccountMapping.objects.create(key=key, account=acc)

        for method, acc in [
            ('CASH', cls.cash), ('MPESA', cls.mpesa), ('BANK', cls.bank),
            ('CHEQUE', cls.cash), ('OTHER', cls.cash),
        ]:
            PaymentMethodAccount.objects.create(
                payment_method=method, financial_year=None, account=acc, is_active=True)

        cls.fy = FinancialYear.objects.create(
            name='FY2026', start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31), is_active=True)
        cls.period = AccountingPeriod.objects.create(
            financial_year=cls.fy, name='Jan 2026',
            start_date=date(2026, 1, 1), end_date=date(2026, 1, 31), status='OPEN')

        cls.school_class = SchoolClass.objects.create(grade='10', stream='East')
        cls.student = Student.objects.create(
            admission_number='ADM001', first_name='Jane', last_name='Wanjiku',
            school_class=cls.school_class, opening_balance=D('0.00'),
            admission_date=date(2026, 1, 1))

    def make_charge(self, amount='10000.00', day=5, desc='Term 1 fees'):
        return FeeCharge.objects.create(
            student=self.student, description=desc,
            amount=D(amount), charge_date=date(2026, 1, day))

    def make_payment(self, amount='5000.00', day=10, method='CASH',
                      ref='', idem=None):
        return FeePayment.objects.create(
            student=self.student, amount=D(amount),
            payment_method=method, transaction_reference=ref,
            payment_date=date(2026, 1, day),
            idempotency_key=idem)

    def account_balance(self, account):
        agg = JournalLine.objects.filter(
            journal_entry__status__in=('POSTED', 'REVERSED'),
            account=account,
        ).aggregate(
            d=__import__('django.db.models', fromlist=['Sum']).Sum('debit'),
            c=__import__('django.db.models', fromlist=['Sum']).Sum('credit'),
        )
        return (agg['d'] or D('0.00')) - (agg['c'] or D('0.00'))


class TestStudentFeeStatement(AccountingBaseTestCase):
    def test_statement_includes_unposted_fee_records(self):
        charge = self.make_charge(amount='1200.00', day=5)
        payment = self.make_payment(amount='200.00', day=10, ref='MPESA-001')

        statement = reports.student_statement(student_id=self.student.pk)

        self.assertEqual(len(statement['rows']), 2)
        self.assertEqual(statement['rows'][0]['ref'], f'CHG-{charge.pk}')
        self.assertEqual(statement['rows'][1]['ref'], 'MPESA-001')
        self.assertEqual(statement['total_charges'], D('1200.00'))
        self.assertEqual(statement['total_payments'], D('200.00'))
        self.assertEqual(statement['closing_balance'], self.student.balance)

    def test_statement_excludes_reversed_fee_records(self):
        charge = self.make_charge(amount='1200.00', day=5)
        reversal = JournalEntry.objects.create(
            entry_number='JE-STATEMENT-REVERSAL',
            entry_date=date(2026, 1, 15),
            period=self.period,
            financial_year=self.fy,
            status='POSTED',
            source_type='REVERSAL',
        )
        charge.reversed_by_journal = reversal
        charge.save(update_fields=['reversed_by_journal'])

        statement = reports.student_statement(student_id=self.student.pk)

        self.assertEqual(statement['rows'], [])
        self.assertEqual(statement['total_charges'], D('0.00'))


@override_settings(MPESA={'CALLBACK_URL': 'https://payments.example.com/api/mpesa/callback/'})
class TestMpesaInitiation(AccountingBaseTestCase):
    def setUp(self):
        self.user = _User.objects.create_user(
            username='mpesa-student-test',
            password='test-password',
        )
        profile = _UserProfile.objects.get(user=self.user)
        profile.role = 'STUDENT'
        profile.student = self.student
        profile.save(update_fields=['role', 'student'])
        self.client.force_login(self.user)

    @unittest.mock.patch('myapp.mpesa_views.client')
    def test_stk_push_uses_sdk_description_argument(self, mpesa_client):
        mpesa_client.stk_push.return_value.checkout_request_id = 'checkout-test-001'
        mpesa_client.stk_push.return_value.response_code = '0'
        payload = {
            'student_id': self.student.pk,
            'phone': '0712 345 678',
            'amount': '100',
        }

        response = self.client.post(
            '/api/mpesa/pay/',
            data=json.dumps(payload),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200, response.content)
        mpesa_client.stk_push.assert_called_once_with(
            phone='254712345678',
            amount=100,
            account_reference=f'ADM{self.student.admission_number}',
            description='School Fees Payment',
        )
        self.assertTrue(
            PendingMpesaPayment.objects.filter(
                checkout_request_id='checkout-test-001',
                student=self.student,
            ).exists()
        )

    @unittest.mock.patch('myapp.mpesa_views.client')
    def test_stk_push_rejects_unauthenticated_requests(self, mpesa_client):
        self.client.logout()
        response = self.client.post(
            '/api/mpesa/pay/',
            data=json.dumps({
                'student_id': self.student.pk,
                'phone': '0712345678',
                'amount': '100',
            }),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 401)
        mpesa_client.stk_push.assert_not_called()

    @unittest.mock.patch('myapp.mpesa_views.client')
    def test_stk_push_rejects_local_callback_urls(self, mpesa_client):
        with self.settings(MPESA={'CALLBACK_URL': 'https://127.0.0.1/api/mpesa/callback/'}):
            response = self.client.post(
                '/api/mpesa/pay/',
                data=json.dumps({
                    'student_id': self.student.pk,
                    'phone': '0712345678',
                    'amount': '100',
                }),
                content_type='application/json',
            )

        self.assertEqual(response.status_code, 503)
        self.assertIn('publicly reachable', response.json()['error'])
        mpesa_client.stk_push.assert_not_called()

    @unittest.mock.patch('myapp.mpesa_views.services.post_fee_payment')
    @unittest.mock.patch('myapp.mpesa_views.parse_stk_callback')
    def test_successful_callback_records_payment_once(self, parse_callback, post_payment):
        pending = PendingMpesaPayment.objects.create(
            checkout_request_id='checkout-callback-test',
            student=self.student,
            amount=D('100.00'),
            phone='254712345678',
        )
        parse_callback.return_value = SimpleNamespace(
            is_successful=True,
            checkout_request_id='checkout-callback-test',
            amount=100,
            receipt_number='QGH7TEST',
        )
        payload = json.dumps({'Body': {}})

        first_response = self.client.post(
            '/api/mpesa/callback/',
            data=payload,
            content_type='application/json',
        )
        second_response = self.client.post(
            '/api/mpesa/callback/',
            data=payload,
            content_type='application/json',
        )

        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(second_response.status_code, 200)
        self.assertEqual(FeePayment.objects.filter(transaction_reference='QGH7TEST').count(), 1)
        pending.refresh_from_db()
        self.assertTrue(pending.is_completed)
        post_payment.assert_called_once()


# ============================================================
# 1. Balanced journal can be posted
# ============================================================
class TestBalancedJournal(AccountingBaseTestCase):
    def test_balanced_journal_posts(self):
        entry = JournalEntry.objects.create(
            entry_number='JE-TEST-1', entry_date=date(2026, 1, 5),
            period=self.period, financial_year=self.fy,
            status='DRAFT', source_type='MANUAL')
        JournalLine.objects.create(
            journal_entry=entry, account=self.cash, debit=D('500.00'))
        JournalLine.objects.create(
            journal_entry=entry, account=self.income, credit=D('500.00'))

        services._post(entry)
        entry.refresh_from_db()
        self.assertEqual(entry.status, 'POSTED')
        self.assertEqual(self.account_balance(self.cash), D('500.00'))
        self.assertEqual(self.account_balance(self.income), D('-500.00'))


# ============================================================
# 2. Unbalanced journal cannot be posted
# ============================================================
class TestUnbalancedJournal(AccountingBaseTestCase):
    def test_unbalanced_journal_rejected(self):
        entry = JournalEntry.objects.create(
            entry_number='JE-TEST-2', entry_date=date(2026, 1, 5),
            period=self.period, financial_year=self.fy,
            status='DRAFT', source_type='MANUAL')
        JournalLine.objects.create(
            journal_entry=entry, account=self.cash, debit=D('500.00'))
        JournalLine.objects.create(
            journal_entry=entry, account=self.income, credit=D('499.99'))

        with self.assertRaises(ValidationError):
            services._post(entry)
        entry.refresh_from_db()
        self.assertEqual(entry.status, 'DRAFT')


# ============================================================
# 3. Draft journals do not affect balances
# ============================================================
class TestDraftDoesNotAffectBalances(AccountingBaseTestCase):
    def test_draft_ignored_in_balances(self):
        charge = self.make_charge()
        self.assertEqual(charge.posting_status, 'DRAFT')
        self.assertEqual(self.account_balance(self.receivable), D('0.00'))
        self.assertEqual(self.account_balance(self.deferred), D('0.00'))
        self.assertEqual(self.student.balance, D('10000.00'))


# ============================================================
# 4. Posted journals affect balances correctly
# ============================================================
class TestPostedJournalAffectsBalances(AccountingBaseTestCase):
    def test_posted_charge_hits_gl(self):
        charge = self.make_charge('10000.00')
        services.post_fee_charge(fee_charge_id=charge.pk, posted_by='bursar')

        charge.refresh_from_db()
        self.assertEqual(charge.posting_status, 'POSTED')
        self.assertIsNotNone(charge.journal_entry)
        self.assertEqual(self.account_balance(self.receivable), D('10000.00'))
        self.assertEqual(self.account_balance(self.deferred), D('-10000.00'))
        self.assertEqual(self.account_balance(self.income), D('0.00'))


# ============================================================
# 5. Posted journals cannot be edited or deleted
# ============================================================
class TestImmutability(AccountingBaseTestCase):
    def test_posted_entry_cannot_be_deleted(self):
        charge = self.make_charge()
        services.post_fee_charge(fee_charge_id=charge.pk)
        charge.refresh_from_db()
        entry = JournalEntry.objects.get(pk=charge.journal_entry_id)
        with self.assertRaises(ValidationError):
            entry.delete()

    def test_posted_entry_line_cannot_be_changed(self):
        charge = self.make_charge()
        services.post_fee_charge(fee_charge_id=charge.pk)
        charge.refresh_from_db()
        line = JournalLine.objects.filter(
            journal_entry_id=charge.journal_entry_id).first()
        line.credit = D('999999.00')
        with self.assertRaises(ValidationError):
            line.full_clean()

    def test_posted_payment_cannot_be_deleted(self):
        payment = self.make_payment('5000.00')
        services.post_fee_payment(fee_payment_id=payment.pk)
        payment.refresh_from_db()
        self.assertEqual(payment.posting_status, 'POSTED')
        with self.assertRaises(ValidationError):
            payment.delete()


# ============================================================
# 6. Reversal cancels original posting
# ============================================================
class TestReversal(AccountingBaseTestCase):
    def test_reversal_zeroes_net_effect(self):
        charge = self.make_charge('10000.00')
        services.post_fee_charge(fee_charge_id=charge.pk)
        charge.refresh_from_db()
        original = charge.journal_entry
        self.assertEqual(self.account_balance(self.receivable), D('10000.00'))

        with unittest.mock.patch(
            'myapp.services.timezone.localdate',
            return_value=date(2026, 1, 20),
        ):
            rev = services.reverse_journal(
                journal_entry_id=original.pk, reason='Wrong amount',
                posted_by='bursar')

        original.refresh_from_db()
        charge.refresh_from_db()
        self.assertEqual(original.status, 'REVERSED')
        self.assertEqual(charge.posting_status, 'REVERSED')
        self.assertEqual(rev.status, 'POSTED')
        self.assertEqual(self.account_balance(self.receivable), D('0.00'))
        self.assertEqual(self.account_balance(self.deferred), D('0.00'))

    def test_cannot_reverse_twice(self):
        charge = self.make_charge()
        services.post_fee_charge(fee_charge_id=charge.pk)
        charge.refresh_from_db()

        with unittest.mock.patch(
            'myapp.services.timezone.localdate',
            return_value=date(2026, 1, 20),
        ):
            services.reverse_journal(
                journal_entry_id=charge.journal_entry_id, reason='x')
            with self.assertRaises(ValidationError):
                services.reverse_journal(
                    journal_entry_id=charge.journal_entry_id, reason='y')


# ============================================================
# 7. Fee charges update correct balances
# ============================================================
class TestChargeBalances(AccountingBaseTestCase):
    def test_charge_increases_receivable_and_deferred(self):
        services.post_fee_charge(fee_charge_id=self.make_charge('12000.00').pk)
        services.post_fee_charge(fee_charge_id=self.make_charge(
            '3000.00', day=6, desc='Activity fee').pk)
        self.assertEqual(self.account_balance(self.receivable), D('15000.00'))
        self.assertEqual(self.account_balance(self.deferred), D('-15000.00'))
        self.student.refresh_from_db()
        self.assertEqual(self.student.balance, D('15000.00'))


# ============================================================
# 8. Student payments update correct balances
# ============================================================
class TestPaymentBalances(AccountingBaseTestCase):
    def test_payment_reduces_receivable(self):
        services.post_fee_charge(fee_charge_id=self.make_charge('10000.00').pk)
        services.post_fee_payment(
            fee_payment_id=self.make_payment('6000.00').pk)
        self.assertEqual(self.account_balance(self.receivable), D('4000.00'))
        self.assertEqual(self.account_balance(self.cash), D('6000.00'))
        self.student.refresh_from_db()
        self.assertEqual(self.student.balance, D('4000.00'))


# ============================================================
# 9. Overpayment produces a credit balance
# ============================================================
class TestOverpayment(AccountingBaseTestCase):
    def test_overpayment_becomes_liability(self):
        services.post_fee_charge(fee_charge_id=self.make_charge('10000.00').pk)
        services.post_fee_payment(
            fee_payment_id=self.make_payment('15000.00').pk)

        self.student.refresh_from_db()
        self.assertEqual(self.student.balance, D('-5000.00'))
        self.assertEqual(self.account_balance(self.receivable), D('0.00'))
        self.assertEqual(self.account_balance(self.cash), D('15000.00'))
        self.assertEqual(self.account_balance(self.credit_liab), D('-5000.00'))


# ============================================================
# 10. Duplicate payment posting is prevented
# ============================================================
class TestDuplicatePayment(AccountingBaseTestCase):
    def test_db_rejects_duplicate_idempotency_key(self):
        self.make_payment('1000.00', idem='MPESA-XYZ-001')
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.make_payment('1000.00', idem='MPESA-XYZ-001')

    def test_service_blocks_double_posting(self):
        payment = self.make_payment('1000.00', idem='MPESA-XYZ-002')
        services.post_fee_payment(fee_payment_id=payment.pk)
        again = services.post_fee_payment(fee_payment_id=payment.pk)
        self.assertEqual(again.pk, payment.pk)
        self.assertEqual(self.account_balance(self.cash), D('1000.00'))


# ============================================================
# 11. Closed periods reject transactions
# ============================================================
class TestClosedPeriod(AccountingBaseTestCase):
    def test_closed_period_rejects_charge(self):
        charge = self.make_charge()
        self.period.status = 'CLOSED'
        self.period.save()
        with self.assertRaises(ValidationError):
            services.post_fee_charge(fee_charge_id=charge.pk)

    def test_closed_year_rejects_payment(self):
        payment = self.make_payment()
        self.fy.is_closed = True
        self.fy.save()
        with self.assertRaises(ValidationError):
            services.post_fee_payment(fee_payment_id=payment.pk)


# ============================================================
# 12. Trial Balance debits == credits; reports calculate
# ============================================================
class TestTrialBalanceAndReports(AccountingBaseTestCase):
    def _trial_balance(self):
        rows = (
            JournalLine.objects
            .filter(journal_entry__status__in=('POSTED', 'REVERSED'))
            .values('account__account_code', 'account__account_name')
            .annotate(
                debit=__import__('django.db.models', fromlist=['Sum']).Sum('debit'),
                credit=__import__('django.db.models', fromlist=['Sum']).Sum('credit'),
            )
            .order_by('account__account_code')
        )
        total_d = sum((r['debit'] or D('0.00')) for r in rows)
        total_c = sum((r['credit'] or D('0.00')) for r in rows)
        return rows, total_d, total_c

    def test_trial_balance_balances(self):
        services.post_fee_charge(fee_charge_id=self.make_charge('10000.00').pk)
        services.post_fee_payment(
            fee_payment_id=self.make_payment('4000.00', method='MPESA',
                                             ref='QGH7', idem='MPESA-QGH7').pk)
        services.post_fee_payment(
            fee_payment_id=self.make_payment('12000.00', day=15, method='BANK',
                                             ref='BNK1', idem='BANK-BNK1').pk)

        rows, td, tc = self._trial_balance()
        self.assertEqual(td, tc)
        self.assertEqual(td, D('26000.00'))

        income_rows = [r for r in rows if r['account__account_code'].startswith('4')]
        self.assertTrue(all((r['credit'] or D('0.00')) == (r['debit'] or D('0.00'))
                            for r in income_rows))

        services.recognize_fee_income(
            charge_ids=[FeeCharge.objects.first().pk],
            recognition_date=date(2026, 1, 31))
        rows, td, tc = self._trial_balance()
        self.assertEqual(td, tc)
        income = sum((r['credit'] or D('0.00')) - (r['debit'] or D('0.00'))
                     for r in rows if r['account__account_code'].startswith('4'))
        self.assertEqual(income, D('10000.00'))

    def test_balance_sheet_groups_balances_and_includes_as_of_date(self):
        services.post_fee_charge(fee_charge_id=self.make_charge('10000.00', day=5).pk)
        services.post_fee_payment(
            fee_payment_id=self.make_payment('4000.00', day=10).pk,
        )

        sheet = reports.balance_sheet(as_of=date(2026, 1, 10))

        self.assertEqual(sheet['total_assets'], D('10000.00'))
        self.assertEqual(sheet['total_liabilities'], D('10000.00'))
        self.assertEqual(sheet['total_equity'], D('0.00'))
        self.assertEqual(
            sheet['total_assets'],
            sheet['total_liabilities'] + sheet['total_equity'],
        )
        self.assertEqual(sheet['as_of'], date(2026, 1, 10))

    def test_outstanding_reports_respect_the_as_of_date(self):
        services.post_fee_charge(fee_charge_id=self.make_charge('10000.00', day=5).pk)
        services.post_fee_payment(
            fee_payment_id=self.make_payment('4000.00', day=10).pk,
        )
        services.post_fee_payment(
            fee_payment_id=self.make_payment('3000.00', day=20).pk,
        )

        mid_month = reports.outstanding_by_student(as_of=date(2026, 1, 15))
        month_end = reports.outstanding_by_student(as_of=date(2026, 1, 31))
        class_totals = reports.outstanding_by_class(as_of=date(2026, 1, 15))

        self.assertEqual(mid_month[0]['balance'], D('6000.00'))
        self.assertEqual(month_end[0]['balance'], D('3000.00'))
        self.assertEqual(class_totals[0]['total'], D('6000.00'))

    @unittest.mock.patch(
        'myapp.services.timezone.localdate',
        return_value=date(2026, 1, 20),
    )
    def test_outstanding_balance_includes_fee_reversal(self, _localdate):
        services.post_fee_charge(fee_charge_id=self.make_charge('10000.00', day=5).pk)
        payment = self.make_payment('4000.00', day=10)
        services.post_fee_payment(fee_payment_id=payment.pk)
        payment.refresh_from_db()

        services.reverse_journal(
            journal_entry_id=payment.journal_entry_id,
            reason='Incorrect fee payment',
            posted_by='test-bursar',
        )

        outstanding = reports.outstanding_by_student(as_of=date(2026, 1, 21))

        self.assertEqual(outstanding[0]['balance'], D('10000.00'))


# ============================================================
# 13. Admin pages load without field mismatch
# ============================================================
class TestAdminPagesLoad(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = _User.objects.create_superuser(
            username='admin_test', email='admin@example.com', password='x',
        )

    def setUp(self):
        self.client.force_login(self.user)

    def test_adding_accounting_period_loads(self):
        resp = self.client.get('/admin/myapp/accountingperiod/add/')
        self.assertEqual(resp.status_code, 200)

    def test_adding_financial_year_loads(self):
        resp = self.client.get('/admin/myapp/financialyear/add/')
        self.assertEqual(resp.status_code, 200)

    def test_adding_fee_charge_loads(self):
        resp = self.client.get('/admin/myapp/feepayment/add/')
        self.assertEqual(resp.status_code, 200)

    def test_adding_fee_payment_loads(self):
        resp = self.client.get('/admin/myapp/feepayment/add/')
        self.assertEqual(resp.status_code, 200)

    def test_adding_journal_entry_blocked(self):
        resp = self.client.get('/admin/myapp/journalentry/add/')
        self.assertEqual(resp.status_code, 403)


# ============================================================
# 14. Phase 0 — Roles and authentication
# ============================================================
class TestPhase0Auth(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.student = Student.objects.create(
            admission_number='ADM100',
            first_name='Alice',
            last_name='Wanjiru',
            school_class=SchoolClass.objects.create(grade='11', stream='North'),
            admission_date=date(2026, 1, 1),
        )
        cls.student_user = _User.objects.create_user(
            username='alice wanjiru', password='ADM100',
        )
        p, _ = _UserProfile.objects.get_or_create(user=cls.student_user)
        p.role = 'STUDENT'
        p.student = cls.student
        p.save()

        cls.bursar = _User.objects.create_user(
            username='bursar1', password='x',
        )
        p, _ = _UserProfile.objects.get_or_create(user=cls.bursar)
        p.role = 'BURSAR'
        p.save()

        cls.officer = _User.objects.create_user(
            username='officer1', password='x',
        )
        p, _ = _UserProfile.objects.get_or_create(user=cls.officer)
        p.role = 'ACADEMIC_OFFICER'
        p.save()

    def test_login_returns_role_and_student(self):
        resp = self.client.post(
            '/api/auth/login/',
            data={'username': 'alice wanjiru', 'password': 'ADM100'},
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['role'], 'STUDENT')
        self.assertEqual(data['student_ids'], [self.student.pk])

    def test_login_invalid_credentials(self):
        resp = self.client.post(
            '/api/auth/login/',
            data={'username': 'alice wanjiru', 'password': 'wrong'},
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 401)

    def test_me_requires_login(self):
        resp = self.client.get('/api/auth/me/')
        self.assertIn(resp.status_code, (401, 403))

    def test_me_returns_role_when_logged_in(self):
        self.client.force_login(self.student_user)
        resp = self.client.get('/api/auth/me/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['role'], 'STUDENT')

    def test_student_cannot_create_charge(self):
        self.client.force_login(self.student_user)
        resp = self.client.post(
            '/api/charges/create-and-post/',
            data={
                'student': self.student.pk,
                'description': 'Attempt by student',
                'amount': '1000.00',
                'charge_date': '2026-01-15',
            },
            content_type='application/json',
        )
        self.assertIn(resp.status_code, (401, 403))

    def test_create_student_login_command(self):
        from io import StringIO
        from django.core.management import call_command
        Student.objects.create(
            admission_number='ADM200',
            first_name='Bob',
            last_name='Otieno',
            school_class=self.student.school_class,
            admission_date=date(2026, 1, 1),
        )
        out = StringIO()
        call_command('create_student_login', 'ADM200', stdout=out)
        self.assertTrue(_User.objects.filter(username='bob otieno').exists())
        user = _User.objects.get(username='bob otieno')
        self.assertTrue(user.check_password('ADM200'))
        self.assertEqual(user.profile.role, 'STUDENT')
        self.assertEqual(user.profile.student.admission_number, 'ADM200')


# ============================================================
# 15. Phase 1 — Student portal isolation
# ============================================================
class TestStudentPortalIsolation(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.class_a = SchoolClass.objects.create(grade='10', stream='A')
        cls.student_a = Student.objects.create(
            admission_number='ADM001', first_name='Alice', last_name='Wanjiru',
            school_class=cls.class_a, admission_date=date(2026, 1, 1),
        )
        cls.student_b = Student.objects.create(
            admission_number='ADM002', first_name='Bob', last_name='Otieno',
            school_class=cls.class_a, admission_date=date(2026, 1, 1),
        )

        cls.user_a = _User.objects.create_user(
            username='alice wanjiru', password='ADM001',
        )
        p, _ = _UserProfile.objects.get_or_create(user=cls.user_a)
        p.role = 'STUDENT'
        p.student = cls.student_a
        p.save()

        cls.bursar = _User.objects.create_user(
            username='bursar1', password='x',
        )
        p, _ = _UserProfile.objects.get_or_create(user=cls.bursar)
        p.role = 'BURSAR'
        p.save()

    def test_student_sees_only_self_in_students_list(self):
        self.client.force_login(self.user_a)
        resp = self.client.get('/api/students/')
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        results = data.get('results', data) if isinstance(data, dict) else data
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]['admission_number'], 'ADM001')

    def test_bursar_sees_all_students(self):
        self.client.force_login(self.bursar)
        resp = self.client.get('/api/students/')
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        results = data.get('results', data) if isinstance(data, dict) else data
        self.assertGreaterEqual(len(results), 2)

    def test_student_cannot_read_other_student_statement(self):
        self.client.force_login(self.user_a)
        resp = self.client.get(
            f'/api/reports/student-statement/{self.student_b.pk}/'
        )
        self.assertEqual(resp.status_code, 403)

    def test_student_can_read_own_statement(self):
        self.client.force_login(self.user_a)
        resp = self.client.get(
            f'/api/reports/student-statement/{self.student_a.pk}/'
        )
        self.assertEqual(resp.status_code, 200)

    def test_portal_me_returns_only_own_data(self):
        self.client.force_login(self.user_a)
        resp = self.client.get('/api/portal/me/')
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['student']['admission_number'], 'ADM001')
        self.assertEqual(data['role'], 'STUDENT')

    def test_portal_requires_student_link(self):
        self.client.force_login(self.bursar)
        resp = self.client.get('/api/portal/me/')
        self.assertEqual(resp.status_code, 403)


# ============================================================
# 16. Phase 2a — Academic Models
# ============================================================
class TestAcademicsModels(AccountingBaseTestCase):

    def test_absent_mark_defaults_to_zero(self):
        grade = Grade.objects.create(name='Grade 10', level=10)
        subj = Subject.objects.create(code='MATH', name='Math', allows_project=False)
        gs = GradeSubject.objects.create(grade=grade, subject=subj, is_core=True)
        
        term = AcademicTerm.objects.create(
            financial_year=self.fy, term_number=1, 
            opening_date=date(2026,1,1), closing_date=date(2026,4,1)
        )
        atype = AssessmentType.objects.create(code='MID', name='Midterm')
        assess = Assessment.objects.create(academic_term=term, grade_subject=gs, assessment_type=atype)
        
        # Create a mark without a score (absent)
        mark = Mark.objects.create(assessment=assess, student=self.student, score=None)
        
        # Should default to 0.00
        self.assertEqual(mark.score, D('0.00'))


# ============================================================
# 17. Phase 2b — Grade Computation
# ============================================================
class TestGradeComputation(AccountingBaseTestCase):

    def setUp(self):
        # 1. Seed the grade scale for the test database
        scales = [
            ('A', 80, 100), ('A-', 75, 79), ('B+', 70, 74), ('B', 65, 69),
            ('B-', 60, 64), ('C+', 55, 59), ('C', 50, 54), ('C-', 45, 49),
            ('D+', 40, 44), ('D', 35, 39), ('D-', 30, 34), ('E', 0, 29)
        ]
        for letter, min_s, max_s in scales:
            GradeScale.objects.create(letter=letter, min_score=D(min_s), max_score=D(max_s))

        # 2. Setup the academic models
        self.grade = Grade.objects.create(name='Grade 10', level=10)
        self.math = Subject.objects.create(code='MATH', name='Math', allows_project=False)
        self.art = Subject.objects.create(code='ART', name='Art', allows_project=True)
        
        self.gs_math = GradeSubject.objects.create(grade=self.grade, subject=self.math, is_core=True)
        self.gs_art = GradeSubject.objects.create(grade=self.grade, subject=self.art, is_core=False)
        
        self.term = AcademicTerm.objects.create(
            financial_year=self.fy, term_number=1, 
            opening_date=date(2026,1,1), closing_date=date(2026,4,1)
        )
        
        self.mid = AssessmentType.objects.create(code='MID', name='Midterm')
        self.end = AssessmentType.objects.create(code='END', name='Endterm')
        self.proj = AssessmentType.objects.create(code='PROJ', name='Project')

    def test_math_50_50_computation(self):
        a_mid = Assessment.objects.create(academic_term=self.term, grade_subject=self.gs_math, assessment_type=self.mid, max_score=100)
        a_end = Assessment.objects.create(academic_term=self.term, grade_subject=self.gs_math, assessment_type=self.end, max_score=100)

        Mark.objects.create(assessment=a_mid, student=self.student, score=80)
        Mark.objects.create(assessment=a_end, student=self.student, score=90)

        score, letter = compute_term_result(self.student, self.term, self.gs_math)
        self.assertEqual(score, D('85.00'))
        self.assertEqual(letter, 'A')

    def test_art_40_40_20_computation(self):
        a_mid = Assessment.objects.create(academic_term=self.term, grade_subject=self.gs_art, assessment_type=self.mid, max_score=100)
        a_end = Assessment.objects.create(academic_term=self.term, grade_subject=self.gs_art, assessment_type=self.end, max_score=100)
        a_proj = Assessment.objects.create(academic_term=self.term, grade_subject=self.gs_art, assessment_type=self.proj, max_score=100)

        Mark.objects.create(assessment=a_mid, student=self.student, score=70)
        Mark.objects.create(assessment=a_end, student=self.student, score=80)
        Mark.objects.create(assessment=a_proj, student=self.student, score=90)

        score, letter = compute_term_result(self.student, self.term, self.gs_art)
        self.assertEqual(score, D('78.00'))
        self.assertEqual(letter, 'A-')

    def test_missing_mark_counts_as_zero(self):
        a_mid = Assessment.objects.create(academic_term=self.term, grade_subject=self.gs_math, assessment_type=self.mid, max_score=100)
        a_end = Assessment.objects.create(academic_term=self.term, grade_subject=self.gs_math, assessment_type=self.end, max_score=100)

        # Only creates mark for Mid (80). End is missing.
        Mark.objects.create(assessment=a_mid, student=self.student, score=80)
        
        # Because End is missing, it counts as 0.
        # (80 * 0.5) + (0 * 0.5) = 40.
        score, letter = compute_term_result(self.student, self.term, self.gs_math)
        
        self.assertEqual(score, D('40.00'))
        self.assertEqual(letter, 'D+') # 40 falls in D+


# ============================================================
# 18. Phase 2c — Academic APIs
# ============================================================
# ============================================================
# 18. Phase 2c & 2d — Academic APIs & Publish Workflow
# ============================================================
class TestAcademicAPIs(AccountingBaseTestCase):

    def setUp(self):
        from profiles.models import UserProfile
        from django.contrib.auth.models import User
        
        # 1. Setup Grade Scale
        GradeScale.objects.create(letter='A', min_score=80, max_score=100)
        GradeScale.objects.create(letter='E', min_score=0, max_score=79)

        # 2. Setup Academics
        self.grade = Grade.objects.create(name='Grade 10', level=10)
        self.math = Subject.objects.create(code='MATH', name='Math', allows_project=False)
        self.gs_math = GradeSubject.objects.create(grade=self.grade, subject=self.math, is_core=True)
        self.term = AcademicTerm.objects.create(
            financial_year=self.fy, term_number=1, 
            opening_date=date(2026,1,1), closing_date=date(2026,4,1)
        )
        self.mid = AssessmentType.objects.create(code='MID', name='Midterm')
        self.end = AssessmentType.objects.create(code='END', name='Endterm')
        
        self.assess_mid = Assessment.objects.create(academic_term=self.term, grade_subject=self.gs_math, assessment_type=self.mid)
        self.assess_end = Assessment.objects.create(academic_term=self.term, grade_subject=self.gs_math, assessment_type=self.end)

        # 3. Setup Users
        self.student_user = _User.objects.create_user(username='jane', password='ADM001')
        p, _ = _UserProfile.objects.get_or_create(user=self.student_user)
        p.role = 'STUDENT'
        p.student = self.student
        p.save()

        self.officer = _User.objects.create_user(username='officer', password='x')
        p, _ = _UserProfile.objects.get_or_create(user=self.officer)
        p.role = 'ACADEMIC_OFFICER'
        p.save()

        self.principal = _User.objects.create_user(username='principal', password='x')
        p, _ = _UserProfile.objects.get_or_create(user=self.principal)
        p.role = 'PRINCIPAL'
        p.save()

    def test_officer_can_enter_marks(self):
        self.client.force_login(self.officer)
        resp = self.client.post(
            f'/api/academics/assessments/{self.assess_mid.pk}/enter_marks/',
            data={'marks': [{'student_id': self.student.pk, 'score': 85}]},
            content_type='application/json'
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Mark.objects.count(), 1)
        self.assertEqual(Mark.objects.first().score, D('85.00'))

    def test_officer_can_upload_marks_csv_with_whitespace_around_headers(self):
        self.client.force_login(self.officer)
        csv_file = SimpleUploadedFile(
            'marks.csv',
            b' admission_number , score \nADM001,89.5\n',
            content_type='text/csv',
        )

        response = self.client.post(
            f'/api/academics/assessments/{self.assess_mid.pk}/upload_marks/',
            {'file': csv_file},
            format='multipart',
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(
            Mark.objects.get(assessment=self.assess_mid, student=self.student).score,
            D('89.50'),
        )

    def test_invalid_marks_csv_does_not_save_any_marks(self):
        self.client.force_login(self.officer)
        csv_file = SimpleUploadedFile(
            'marks.csv',
            b'admission_number,score\nADM001,89.5\nUNKNOWN,70\n',
            content_type='text/csv',
        )

        response = self.client.post(
            f'/api/academics/assessments/{self.assess_mid.pk}/upload_marks/',
            {'file': csv_file},
            format='multipart',
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(Mark.objects.filter(assessment=self.assess_mid).count(), 0)

    def test_student_cannot_see_unpublished_grades(self):
        # Enter marks (DRAFT status by default)
        Mark.objects.create(assessment=self.assess_mid, student=self.student, score=90)
        Mark.objects.create(assessment=self.assess_end, student=self.student, score=90)
        
        self.client.force_login(self.student_user)
        resp = self.client.get(f'/api/portal/me/report-card/?term_id={self.term.pk}')
        
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        # Results should be empty because assessments are still DRAFT
        self.assertEqual(len(data['results']), 0)

    def test_full_publish_workflow(self):
        # 1. Enter marks
        Mark.objects.create(assessment=self.assess_mid, student=self.student, score=90)
        Mark.objects.create(assessment=self.assess_end, student=self.student, score=90)

        # 2. Officer approves
        self.client.force_login(self.officer)
        resp = self.client.post(f'/api/academics/assessments/{self.assess_mid.pk}/approve/')
        self.assertEqual(resp.status_code, 200)
        resp = self.client.post(f'/api/academics/assessments/{self.assess_end.pk}/approve/')
        self.assertEqual(resp.status_code, 200)

        # 3. Student STILL cannot see it (waiting for Principal)
        self.client.force_login(self.student_user)
        resp = self.client.get(f'/api/portal/me/report-card/?term_id={self.term.pk}')
        self.assertEqual(len(resp.json()['results']), 0)

        # 4. Principal publishes
        self.client.force_login(self.principal)
        resp = self.client.post(f'/api/academics/assessments/{self.assess_mid.pk}/publish/')
        self.assertEqual(resp.status_code, 200)
        resp = self.client.post(f'/api/academics/assessments/{self.assess_end.pk}/publish/')
        self.assertEqual(resp.status_code, 200)

        # 5. Student CAN see it now
        self.client.force_login(self.student_user)
        resp = self.client.get(f'/api/portal/me/report-card/?term_id={self.term.pk}')
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(len(data['results']), 1)
        self.assertEqual(data['results'][0]['score'], '90.00')
        self.assertEqual(data['results'][0]['grade'], 'A')