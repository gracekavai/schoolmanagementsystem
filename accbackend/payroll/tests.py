from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from myapp.models import FinancialYear
from profiles.models import UserProfile
from .calculations import calculate_payroll
from .models import EmploymentContract, PayrollRun, Payslip, Staff


class PayrollRunCreationTests(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='bursar',
            password='test-password',
        )
        profile = UserProfile.objects.get(user=self.user)
        profile.role = 'BURSAR'
        profile.save(update_fields=('role', 'updated_at'))
        self.financial_year = FinancialYear.objects.create(
            name='FY 2026',
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            is_active=True,
        )
        self.client.force_login(self.user)

    def test_bursar_can_create_a_draft_payroll_run(self):
        response = self.client.post(
            '/api/payroll/runs/',
            {
                'period_name': 'December 2026',
                'financial_year': self.financial_year.pk,
            },
            format='json',
        )

        self.assertEqual(response.status_code, 201, getattr(response, 'data', None))
        self.assertEqual(response.data['period_name'], 'December 2026')
        self.assertEqual(response.data['financial_year'], self.financial_year.pk)
        self.assertEqual(response.data['status'], 'DRAFT')

    def test_staff_setup_generates_and_calculates_a_payroll_payslip(self):
        staff_response = self.client.post(
            '/api/payroll/staff/',
            {
                'name': 'Amina Teacher',
                'staff_type': 'BOM_TEACHER',
                'phone': '0700000000',
                'job_title': 'Teacher',
                'basic_salary': '50000.00',
                'start_date': '2026-01-01',
            },
            format='json',
        )
        self.assertEqual(staff_response.status_code, 201, staff_response.data)
        staff = Staff.objects.get(pk=staff_response.data['id'])
        self.assertTrue(staff.is_tax_resident)
        self.assertFalse(staff.nssf_exempt)
        self.assertEqual(staff.contracts.get(is_active=True).basic_salary, Decimal('50000.00'))

        run_response = self.client.post(
            '/api/payroll/runs/',
            {
                'period_name': 'December 2026',
                'financial_year': self.financial_year.pk,
            },
            format='json',
        )
        self.assertEqual(run_response.status_code, 201, run_response.data)
        generate_response = self.client.post(
            f"/api/payroll/runs/{run_response.data['id']}/generate_payslips/",
            {},
            format='json',
        )
        self.assertEqual(generate_response.status_code, 200, generate_response.data)
        self.assertEqual(generate_response.data['generated_count'], 1)

        payslip = Payslip.objects.get(payroll_run_id=run_response.data['id'], staff=staff)
        self.assertEqual(payslip.nssf, Decimal('3000.00'))
        self.assertEqual(payslip.shif, Decimal('1375.00'))
        self.assertEqual(payslip.housing_levy, Decimal('750.00'))
        self.assertEqual(payslip.paye, Decimal('5845.85'))
        self.assertEqual(payslip.net_salary, Decimal('39029.15'))

    def test_payslip_updates_recalculate_pay_and_locked_runs_cannot_be_edited(self):
        staff = Staff.objects.create(
            name='Brian Teacher',
            staff_type='BOM_TEACHER',
        )
        EmploymentContract.objects.create(
            staff=staff,
            job_title='Teacher',
            basic_salary=Decimal('50000.00'),
        )
        payroll = PayrollRun.objects.create(
            period_name='December 2026',
            financial_year=self.financial_year,
        )
        payslip = Payslip.objects.create(
            payroll_run=payroll,
            staff=staff,
            basic_salary=Decimal('50000.00'),
        )

        response = self.client.patch(
            f'/api/payroll/payslips/{payslip.pk}/',
            {'allowances': '10000.00', 'other_deductions': '2000.00'},
            format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        payslip.refresh_from_db()
        payroll.refresh_from_db()
        self.assertEqual(payslip.gross_salary, Decimal('60000.00'))
        self.assertEqual(payslip.shif, Decimal('1650.00'))
        self.assertEqual(payslip.housing_levy, Decimal('900.00'))
        self.assertEqual(payslip.total_deductions, payslip.gross_salary - payslip.net_salary)
        self.assertEqual(payroll.total_gross, Decimal('60000.00'))
        self.assertEqual(payroll.total_net, payslip.net_salary)

        payroll.status = 'APPROVED'
        payroll.save(update_fields=('status',))
        locked_response = self.client.patch(
            f'/api/payroll/payslips/{payslip.pk}/',
            {'allowances': '12000.00'},
            format='json',
        )
        self.assertEqual(locked_response.status_code, 400)

    def test_kenyan_payroll_calculation_applies_tax_relief_and_nssf_exemption(self):
        calculation = calculate_payroll(
            gross_salary=Decimal('50000.00'),
            is_tax_resident=True,
            nssf_exempt=True,
        )
        self.assertEqual(calculation['nssf'], Decimal('0.00'))
        self.assertEqual(calculation['shif'], Decimal('1375.00'))
        self.assertEqual(calculation['housing_levy'], Decimal('750.00'))
        self.assertEqual(calculation['paye'], Decimal('6745.85'))
