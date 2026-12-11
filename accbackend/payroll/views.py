from django.db import transaction
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from profiles.permissions import IsBursar
from .models import Staff, EmploymentContract, PayrollRun, Payslip
from .serializers import StaffSerializer, ContractSerializer, PayrollRunSerializer, PayslipSerializer
from . import services

class StaffViewSet(viewsets.ModelViewSet):
    queryset = Staff.objects.all().order_by('name')
    serializer_class = StaffSerializer
    permission_classes = [IsBursar]

class PayrollRunViewSet(viewsets.ModelViewSet):
    queryset = PayrollRun.objects.all().order_by('-id')
    serializer_class = PayrollRunSerializer
    permission_classes = [IsBursar]

    @action(detail=True, methods=['post'])
    def approve_and_post(self, request, pk=None):
        """Approves the payroll and posts the salaries to the General Ledger."""
        try:
            entry = services.post_payroll_to_gl(pk, request.user.username)
            return Response({'message': f'Payroll posted successfully to GL. Entry: {entry.entry_number}'})
        except Exception as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def generate_payslips(self, request, pk=None):
        payroll = PayrollRun.objects.select_for_update().get(pk=pk)
        if payroll.status != 'DRAFT':
            raise ValidationError('Payslips can only be generated for a draft payroll run.')

        contracts = EmploymentContract.objects.filter(
            staff__is_active=True,
            is_active=True,
        ).select_related('staff').order_by('staff_id', '-start_date', '-id')
        generated = 0
        processed_staff = set()
        existing_staff = set(
            payroll.payslips.values_list('staff_id', flat=True)
        )
        for contract in contracts:
            if contract.staff_id in processed_staff or contract.staff_id in existing_staff:
                continue
            processed_staff.add(contract.staff_id)
            Payslip.objects.create(
                payroll_run=payroll,
                staff=contract.staff,
                basic_salary=contract.basic_salary,
            )
            generated += 1

        if not generated:
            raise ValidationError('No active staff with an active salary contract are available to add.')
        services.refresh_payroll_totals(payroll)
        return Response({
            'message': f'Generated {generated} payslip{"s" if generated != 1 else ""}.',
            'generated_count': generated,
            'payroll_run': PayrollRunSerializer(payroll).data,
        })


class PayslipViewSet(viewsets.ModelViewSet):
    queryset = Payslip.objects.select_related('staff', 'payroll_run').all()
    serializer_class = PayslipSerializer
    permission_classes = [IsBursar]
    filterset_fields = ['payroll_run']
    http_method_names = ['get', 'patch', 'head', 'options']

    def perform_update(self, serializer):
        payslip = self.get_object()
        if payslip.payroll_run.status != 'DRAFT':
            raise ValidationError('Payslips can only be edited while the payroll run is a draft.')
        updated = serializer.save()
        services.refresh_payroll_totals(updated.payroll_run)