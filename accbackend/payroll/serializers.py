from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from .models import EmploymentContract, PayrollRun, Payslip, Staff
from .calculations import calculate_payroll


class StaffSerializer(serializers.ModelSerializer):
    is_tax_resident = serializers.BooleanField(required=False, default=True)
    nssf_exempt = serializers.BooleanField(required=False, default=False)
    job_title = serializers.CharField(max_length=100, required=False)
    basic_salary = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal('0.01'),
        required=False,
    )
    start_date = serializers.DateField(required=False)

    class Meta:
        model = Staff
        fields = (
            'id',
            'name',
            'staff_type',
            'phone',
            'is_tax_resident',
            'nssf_exempt',
            'is_active',
            'job_title',
            'basic_salary',
            'start_date',
        )
        read_only_fields = ('id',)

    def validate(self, attrs):
        if self.instance is None:
            missing = [field for field in ('job_title', 'basic_salary') if field not in attrs]
            if missing:
                raise serializers.ValidationError({
                    field: 'This field is required to set up a salary contract.'
                    for field in missing
                })
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        job_title = validated_data.pop('job_title')
        basic_salary = validated_data.pop('basic_salary')
        start_date = validated_data.pop('start_date', timezone.localdate())
        staff = Staff.objects.create(**validated_data)
        EmploymentContract.objects.create(
            staff=staff,
            job_title=job_title,
            basic_salary=basic_salary,
            start_date=start_date,
        )
        return staff

    @transaction.atomic
    def update(self, instance, validated_data):
        contract_fields = {
            field: validated_data.pop(field)
            for field in ('job_title', 'basic_salary', 'start_date')
            if field in validated_data
        }
        for field, value in validated_data.items():
            setattr(instance, field, value)
        instance.save()

        if contract_fields:
            contract = instance.contracts.filter(is_active=True).order_by('-start_date', '-id').first()
            if contract is None:
                if not {'job_title', 'basic_salary'}.issubset(contract_fields):
                    raise serializers.ValidationError(
                        'Job title and basic salary are required to create a salary contract.'
                    )
                contract_fields.setdefault('start_date', timezone.localdate())
                EmploymentContract.objects.create(staff=instance, **contract_fields)
            else:
                for field, value in contract_fields.items():
                    setattr(contract, field, value)
                contract.save()
        return instance

    def to_representation(self, instance):
        data = super().to_representation(instance)
        contract = instance.contracts.filter(is_active=True).order_by('-start_date', '-id').first()
        data['job_title'] = contract.job_title if contract else ''
        data['basic_salary'] = str(contract.basic_salary) if contract else None
        data['start_date'] = contract.start_date.isoformat() if contract else None
        return data


class ContractSerializer(serializers.ModelSerializer):
    class Meta:
        model = EmploymentContract
        fields = '__all__'


class PayrollRunSerializer(serializers.ModelSerializer):
    class Meta:
        model = PayrollRun
        fields = '__all__'
        read_only_fields = (
            'status',
            'total_gross',
            'total_deductions',
            'total_net',
            'journal_entry',
        )


class PayslipSerializer(serializers.ModelSerializer):
    staff_name = serializers.CharField(source='staff.name', read_only=True)
    job_title = serializers.SerializerMethodField()
    period_name = serializers.CharField(source='payroll_run.period_name', read_only=True)
    gross_salary = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    total_deductions = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)

    class Meta:
        model = Payslip
        fields = '__all__'
        read_only_fields = (
            'id',
            'payroll_run',
            'staff',
            'basic_salary',
            'paye',
            'nssf',
            'shif',
            'housing_levy',
            'net_salary',
            'staff_name',
            'job_title',
            'period_name',
            'gross_salary',
            'total_deductions',
        )

    def get_job_title(self, obj):
        contract = obj.staff.contracts.filter(is_active=True).order_by('-start_date', '-id').first()
        return contract.job_title if contract else ''

    def validate(self, attrs):
        instance = self.instance
        values = {
            field: attrs.get(field, getattr(instance, field) if instance else 0)
            for field in (
                'allowances',
                'pension_contribution',
                'mortgage_interest',
                'post_retirement_medical',
                'insurance_premiums',
                'other_deductions',
            )
        }
        if any(value < 0 for value in values.values()):
            raise serializers.ValidationError('Payroll amounts cannot be negative.')
        calculated = calculate_payroll(
            gross_salary=(instance.basic_salary if instance else 0) + values['allowances'],
            is_tax_resident=instance.staff.is_tax_resident if instance else True,
            nssf_exempt=instance.staff.nssf_exempt if instance else False,
            **{field: value for field, value in values.items() if field != 'allowances'},
        )
        if calculated['net_salary'] < 0:
            raise serializers.ValidationError('Deductions cannot exceed gross salary.')
        return attrs
