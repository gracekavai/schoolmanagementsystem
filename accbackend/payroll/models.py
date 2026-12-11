from decimal import Decimal
from django.db import models
from django.utils import timezone
from myapp.models import FinancialYear, JournalEntry

class Staff(models.Model):
    STAFF_TYPES = [
        ('TSC', 'TSC Teacher'),
        ('BOM_TEACHER', 'BOM Teacher'),
        ('BOM_SUPPORT', 'BOM Support Staff'),
    ]
    name = models.CharField(max_length=150)
    staff_type = models.CharField(max_length=20, choices=STAFF_TYPES)
    phone = models.CharField(max_length=20, blank=True)
    is_tax_resident = models.BooleanField(default=True, db_default=True)
    nssf_exempt = models.BooleanField(default=False, db_default=False)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.name} ({self.get_staff_type_display()})"

class EmploymentContract(models.Model):
    staff = models.ForeignKey(Staff, on_delete=models.PROTECT, related_name='contracts')
    job_title = models.CharField(max_length=100)
    basic_salary = models.DecimalField(max_digits=12, decimal_places=2)
    start_date = models.DateField(default=timezone.localdate)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.staff.name} - {self.job_title}"

class PayrollRun(models.Model):
    STATUS = [
        ('DRAFT', 'Draft'),
        ('APPROVED', 'Approved'),
        ('PAID', 'Paid'),
    ]
    period_name = models.CharField(max_length=50) # e.g., "December 2026"
    financial_year = models.ForeignKey(FinancialYear, on_delete=models.PROTECT)
    status = models.CharField(max_length=15, choices=STATUS, default='DRAFT')
    total_gross = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    total_deductions = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    total_net = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    journal_entry = models.ForeignKey(JournalEntry, on_delete=models.PROTECT, null=True, blank=True)

    def __str__(self):
        return f"Payroll: {self.period_name}"

class Payslip(models.Model):
    payroll_run = models.ForeignKey(PayrollRun, on_delete=models.CASCADE, related_name='payslips')
    staff = models.ForeignKey(Staff, on_delete=models.PROTECT)
    
    basic_salary = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    allowances = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    pension_contribution = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    mortgage_interest = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    post_retirement_medical = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    insurance_premiums = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    
    # Statutory Deductions
    paye = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    nssf = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    shif = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00')) # Formerly NHIF
    housing_levy = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    other_deductions = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    
    net_salary = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))

    @property
    def gross_salary(self):
        return self.basic_salary + self.allowances

    @property
    def total_deductions(self):
        return self.paye + self.nssf + self.shif + self.housing_levy + self.other_deductions

    def save(self, *args, **kwargs):
        from .calculations import calculate_payroll

        calculated = calculate_payroll(
            gross_salary=self.gross_salary,
            is_tax_resident=self.staff.is_tax_resident,
            nssf_exempt=self.staff.nssf_exempt,
            pension_contribution=self.pension_contribution,
            mortgage_interest=self.mortgage_interest,
            post_retirement_medical=self.post_retirement_medical,
            insurance_premiums=self.insurance_premiums,
            other_deductions=self.other_deductions,
        )
        self.paye = calculated['paye']
        self.nssf = calculated['nssf']
        self.shif = calculated['shif']
        self.housing_levy = calculated['housing_levy']
        self.net_salary = calculated['net_salary']
        super().save(*args, **kwargs)