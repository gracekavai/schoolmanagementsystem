from decimal import Decimal
from datetime import date

from django.contrib.auth import get_user_model
from django.db.models import Sum
from django.shortcuts import get_object_or_404
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction

from rest_framework import viewsets, status, mixins
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.permissions import IsAuthenticated, IsAuthenticatedOrReadOnly
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import (
    SchoolClass,
    Student,
    FeeStructure,
    FeeCharge,
    FeePayment,
    AccountingPeriod,
    ChartOfAccount,
    FinancialYear,
    JournalEntry,
    PaymentMethodAccount,
    SystemAccountMapping,
)

from .serializers import (
    SchoolClassSerializer,
    StudentSerializer,
    FeeStructureSerializer,
    FeeChargeSerializer,
    FeePaymentSerializer,
    AccountingPeriodSerializer,
    ChartOfAccountSerializer,
    CreateFeeChargeSerializer,
    CreateFeePaymentSerializer,
    FinancialYearSerializer,
    JournalEntrySerializer,
    PaymentMethodAccountSerializer,
    SystemAccountMappingSerializer,
    CashTransferSerializer,
)

from .permissions import IsBursarOrReadOnly
from . import reports, services
from profiles.models import UserProfile
from profiles.permissions import IsBursar

User = get_user_model()


# ==========================================
# HELPER: SCOPE QUERYSETS BY ROLE
# ==========================================

def scope_to_student(queryset, user, student_field='student'):
    """
    If the user is a student/parent, filter the queryset to only
    include rows where `student_field` matches their linked student.
    Otherwise return the queryset unchanged.
    """
    try:
        if user.profile.role in ('STUDENT', 'PARENT') and user.profile.student_id:
            return queryset.filter(**{f'{student_field}_id': user.profile.student_id})
    except Exception:
        pass
    return queryset


# ==========================================
# SCHOOL CLASS API
# ==========================================

class BaseSchoolViewSet:
    permission_classes = [IsAuthenticatedOrReadOnly]


class SchoolClassViewSet(BaseSchoolViewSet, viewsets.ModelViewSet):
    queryset = SchoolClass.objects.all()
    serializer_class = SchoolClassSerializer

    @action(detail=True, methods=['get'])
    def students(self, request, pk=None):
        school_class = self.get_object()
        # If student, they only see themselves even if they request a class
        qs = Student.objects.filter(school_class=school_class, is_active=True)
        qs = scope_to_student(qs, request.user, student_field='id')
        
        return Response(StudentSerializer(qs, many=True).data)

    @action(detail=True, methods=['get'])
    def balances(self, request, pk=None):
        school_class = self.get_object()
        qs = Student.objects.filter(school_class=school_class, is_active=True)
        qs = scope_to_student(qs, request.user, student_field='id')

        results = []
        for student in qs:
            results.append({
                'admission_number': student.admission_number,
                'student_name': f'{student.first_name} {student.middle_name} {student.last_name}'.strip(),
                'opening_balance': student.opening_balance,
                'total_charges': student.total_charges,
                'total_payments': student.total_payments,
                'balance': student.balance,
            })

        total_balance = sum((s['balance'] for s in results), Decimal('0.00'))

        return Response({
            'class': str(school_class),
            'student_count': len(results),
            'total_balance': total_balance,
            'students': results,
        })


# ==========================================
# STUDENT API
# ==========================================

class StudentViewSet(BaseSchoolViewSet, viewsets.ModelViewSet):
    serializer_class = StudentSerializer
    permission_classes = [IsBursarOrReadOnly]
    search_fields = ['admission_number', 'first_name', 'middle_name', 'last_name']
    filterset_fields = ['school_class', 'is_active']

    @transaction.atomic
    def perform_create(self, serializer):
        student = serializer.save()
        full_name = ' '.join(f'{student.first_name} {student.last_name}'.split())
        base_username = full_name.casefold()[:120]
        username = base_username
        if User.objects.filter(username__iexact=username).exists():
            username = f'{base_username[:100]} {student.admission_number.casefold()[:30]}'

        user = User.objects.create_user(
            username=username,
            password=student.admission_number,
        )
        profile, _ = UserProfile.objects.get_or_create(user=user)
        profile.role = 'STUDENT'
        profile.student = student
        profile.must_change_password = True
        profile.save(update_fields=['role', 'student', 'must_change_password', 'updated_at'])

    def get_queryset(self):
        user = self.request.user
        # If user is a student or parent, restrict queryset to THEIR student record ONLY
        if user.is_authenticated:
            try:
                if user.profile.role in ('STUDENT', 'PARENT'):
                    if user.profile.student_id:
                        return Student.objects.filter(
                            pk=user.profile.student_id,
                        ).select_related('school_class').prefetch_related('subject_enrolments')
                    else:
                        return Student.objects.none()  # No linked student = see nothing
            except Exception:
                pass
        # Staff members see all
        return Student.objects.select_related(
            'school_class',
        ).prefetch_related('subject_enrolments').all()
# ==========================================
# FEE STRUCTURE API
# ==========================================

class FeeStructureViewSet(BaseSchoolViewSet, viewsets.ModelViewSet):
    queryset = FeeStructure.objects.all()
    serializer_class = FeeStructureSerializer
    filterset_fields = ['grade', 'academic_year']


# ==========================================
# ACCOUNTING ACTIONS (Used by the viewsets below)
# ==========================================

class FeeChargeAccountingActions(viewsets.GenericViewSet):
    @action(detail=False, methods=['post'], permission_classes=[IsAuthenticated, IsBursarOrReadOnly], url_path='create-and-post')
    def create_and_post(self, request):
        ser = CreateFeeChargeSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data

        try:
            with transaction.atomic():
                charge = FeeCharge.objects.create(
                    student=data['student'],
                    description=data['description'],
                    amount=data['amount'],
                    charge_date=data['charge_date'],
                    fee_structure=data.get('fee_structure'),
                )
                charge = services.post_fee_charge(fee_charge_id=charge.pk, posted_by=request.user.get_username())
        except DjangoValidationError as exc:
            raise DRFValidationError(getattr(exc, 'messages', None) or str(exc))

        return Response(FeeChargeSerializer(charge).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], permission_classes=[IsAuthenticated, IsBursarOrReadOnly], url_path='post')
    def post_to_gl(self, request, pk=None):
        charge = self.get_object()
        try:
            charge = services.post_fee_charge(fee_charge_id=charge.pk, posted_by=request.user.get_username())
        except DjangoValidationError as exc:
            raise DRFValidationError(getattr(exc, 'messages', None) or str(exc))
        return Response(FeeChargeSerializer(charge).data)

    @action(detail=True, methods=['post'], permission_classes=[IsAuthenticated, IsBursarOrReadOnly], url_path='reverse')
    def reverse(self, request, pk=None):
        charge = self.get_object()
        if not charge.journal_entry_id:
            raise DRFValidationError('Charge is not posted; nothing to reverse.')
        try:
            rev = services.reverse_journal(journal_entry_id=charge.journal_entry_id, reason=request.data.get('reason', 'Reverse from API'), posted_by=request.user.get_username())
        except DjangoValidationError as exc:
            raise DRFValidationError(getattr(exc, 'messages', None) or str(exc))
        charge.refresh_from_db()
        return Response({'charge': FeeChargeSerializer(charge).data, 'reversal_entry': rev.entry_number})


class FeePaymentAccountingActions(viewsets.GenericViewSet):
    @action(detail=False, methods=['post'], permission_classes=[IsAuthenticated, IsBursarOrReadOnly], url_path='create-and-post')
    def create_and_post(self, request):
        ser = CreateFeePaymentSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data

        idem = None
        ref = (data.get('transaction_reference') or '').strip()
        if ref:
            idem = f'{data["payment_method"]}:{ref}'

        try:
            with transaction.atomic():
                payment = FeePayment.objects.create(
                    student=data['student'],
                    amount=data['amount'],
                    payment_method=data['payment_method'],
                    transaction_reference=ref,
                    payment_date=data['payment_date'],
                    description=data.get('description', ''),
                    receipt_number=data.get('receipt_number') or None,
                    idempotency_key=idem,
                )
                payment = services.post_fee_payment(fee_payment_id=payment.pk, posted_by=request.user.get_username())
        except DjangoValidationError as exc:
            raise DRFValidationError(getattr(exc, 'messages', None) or str(exc))

        return Response(FeePaymentSerializer(payment).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], permission_classes=[IsAuthenticated, IsBursarOrReadOnly], url_path='reverse')
    def reverse(self, request, pk=None):
        payment = self.get_object()
        if not payment.journal_entry_id:
            raise DRFValidationError('Payment is not posted; nothing to reverse.')
        try:
            rev = services.reverse_journal(journal_entry_id=payment.journal_entry_id, reason=request.data.get('reason', 'Reverse from API'), posted_by=request.user.get_username())
        except DjangoValidationError as exc:
            raise DRFValidationError(getattr(exc, 'messages', None) or str(exc))
        payment.refresh_from_db()
        return Response({'payment': FeePaymentSerializer(payment).data, 'reversal_entry': rev.entry_number})


# ==========================================
# FEE CHARGES API (Scoped + Accounting)
# ==========================================

class FeeChargeAccountingViewSet(FeeChargeAccountingActions, mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    serializer_class = FeeChargeSerializer
    permission_classes = [IsAuthenticated]
    filterset_fields = ['student', 'charge_date', 'fee_structure', 'posting_status']

    def get_queryset(self):
        return scope_to_student(FeeCharge.objects.select_related('student', 'fee_structure', 'journal_entry').all(), self.request.user)


# ==========================================
# FEE PAYMENTS API (Scoped + Accounting)
# ==========================================

class FeePaymentAccountingViewSet(FeePaymentAccountingActions, mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    serializer_class = FeePaymentSerializer
    permission_classes = [IsAuthenticated]
    filterset_fields = ['student', 'payment_method', 'payment_date', 'posting_status']

    def get_queryset(self):
        return scope_to_student(FeePayment.objects.select_related('student', 'journal_entry').all(), self.request.user)


# ==========================================
# GL CONFIG + JOURNALS
# ==========================================

class ChartOfAccountViewSet(viewsets.ModelViewSet):
    queryset = ChartOfAccount.objects.all()
    serializer_class = ChartOfAccountSerializer
    permission_classes = [IsAuthenticated]
    filterset_fields = ['account_type', 'is_active']


class FinancialYearViewSet(viewsets.ModelViewSet):
    queryset = FinancialYear.objects.all()
    serializer_class = FinancialYearSerializer
    permission_classes = [IsAuthenticated]
    filterset_fields = ['is_active', 'is_closed']


class AccountingPeriodViewSet(viewsets.ModelViewSet):
    queryset = AccountingPeriod.objects.select_related('financial_year').all()
    serializer_class = AccountingPeriodSerializer
    permission_classes = [IsAuthenticated]
    filterset_fields = ['financial_year', 'status']


class SystemAccountMappingViewSet(viewsets.ModelViewSet):
    queryset = SystemAccountMapping.objects.select_related('account').all()
    serializer_class = SystemAccountMappingSerializer
    permission_classes = [IsAuthenticated]


class PaymentMethodAccountViewSet(viewsets.ModelViewSet):
    queryset = PaymentMethodAccount.objects.select_related('account').all()
    serializer_class = PaymentMethodAccountSerializer
    permission_classes = [IsAuthenticated]


class JournalEntryViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = JournalEntry.objects.select_related('period', 'financial_year', 'reversal_of').prefetch_related('lines__account').all()
    serializer_class = JournalEntrySerializer
    permission_classes = [IsAuthenticated]
    filterset_fields = ['status', 'source_type', 'financial_year', 'entry_date']
    search_fields = ['entry_number', 'memo', 'external_reference']

    @action(detail=True, methods=['post'], permission_classes=[IsAuthenticated, IsBursarOrReadOnly], url_path='reverse')
    def reverse(self, request, pk=None):
        entry = self.get_object()
        try:
            rev = services.reverse_journal(journal_entry_id=entry.pk, reason=request.data.get('reason', 'Reverse from API'), posted_by=request.user.get_username())
        except DjangoValidationError as exc:
            raise DRFValidationError(getattr(exc, 'messages', None) or str(exc))
        return Response(JournalEntrySerializer(rev).data)


class CashTransferView(APIView):
    permission_classes = [IsAuthenticated, IsBursarOrReadOnly]

    def post(self, request):
        serializer = CashTransferSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        try:
            entry = services.post_cash_transfer(
                source_account_id=values['source_account'].pk,
                destination_account_id=values['destination_account'].pk,
                amount=values['amount'],
                transfer_date=values['transfer_date'],
                memo=values['memo'],
                external_reference=values.get('external_reference', ''),
                posted_by=request.user.get_username(),
            )
        except DjangoValidationError as exc:
            raise DRFValidationError(getattr(exc, 'messages', None) or str(exc))
        return Response(
            {
                'message': 'Cash/bank transfer posted successfully.',
                'journal_entry': JournalEntrySerializer(entry).data,
            },
            status=status.HTTP_201_CREATED,
        )


# ==========================================
# REPORTS
# ==========================================

def _parse_date(value, default=None):
    if value is None: return default
    if isinstance(value, date): return value
    return date.fromisoformat(value)


class TrialBalanceView(APIView):
    permission_classes = [IsAuthenticated]
    def get(self, request):
        as_of = _parse_date(request.query_params.get('as_of'))
        try: tb = reports.trial_balance(as_of=as_of)
        except ValueError as exc: return Response({'error': str(exc)}, status=500)
        for row in tb['rows']:
            row['debit'], row['credit'] = str(row['debit']), str(row['credit'])
        tb['total_debits'], tb['total_credits'] = str(tb['total_debits']), str(tb['total_credits'])
        tb['as_of'] = str(tb['as_of']) if tb['as_of'] else None
        return Response(tb)


class BalanceSheetView(APIView):
    permission_classes = [IsAuthenticated]
    def get(self, request):
        as_of = _parse_date(request.query_params.get('as_of'))
        try: bs = reports.balance_sheet(as_of=as_of)
        except ValueError as exc: return Response({'error': str(exc)}, status=500)
        for key in ('total_assets', 'total_liabilities', 'total_equity', 'net_profit_for_period'):
            bs[key] = str(bs[key])
        bs['as_of'] = str(bs['as_of']) if bs['as_of'] else None
        return Response(bs)


class IncomeStatementView(APIView):
    permission_classes = [IsAuthenticated]
    def get(self, request):
        start, end = _parse_date(request.query_params.get('start')), _parse_date(request.query_params.get('end'))
        if not start or not end: return Response({'error': 'start and end required'}, status=400)
        pl = reports.income_statement(start=start, end=end)
        for key in ('total_income', 'total_expense', 'net_profit'): pl[key] = str(pl[key])
        for row in pl['income_rows'] + pl['expense_rows']: row['amount'] = str(row['amount'])
        pl['start'], pl['end'] = str(pl['start']), str(pl['end'])
        return Response(pl)


class CashbookView(APIView):
    permission_classes = [IsAuthenticated]
    def get(self, request):
        start, end = _parse_date(request.query_params.get('start')), _parse_date(request.query_params.get('end'))
        if not start or not end: return Response({'error': 'start and end required'}, status=400)
        cb = reports.cashbook(start=start, end=end)
        for row in cb['rows']: row['receipt_in'], row['payment_out'] = str(row['receipt_in']), str(row['payment_out'])
        for key in ('total_in', 'total_out', 'net'): cb[key] = str(cb[key])
        cb['start'], cb['end'] = str(cb['start']), str(cb['end'])
        return Response(cb)


class JournalRegisterView(APIView):
    permission_classes = [IsAuthenticated]
    def get(self, request):
        start, end = _parse_date(request.query_params.get('start')), _parse_date(request.query_params.get('end'))
        jr = reports.journal_register(start=start, end=end, source_type=request.query_params.get('source_type'))
        for row in jr['rows']:
            row['debits'], row['credits'], row['entry_date'] = str(row['debits']), str(row['credits']), str(row['entry_date'])
        return Response(jr)


class StudentStatementView(APIView):
    permission_classes = [IsAuthenticated]
    def get(self, request, student_id):
        # Security check: Student can only view their own
        try:
            if request.user.profile.role in ('STUDENT', 'PARENT'):
                if request.user.profile.student_id != int(student_id):
                    return Response({'error': 'You can only view your own statement.'}, status=403)
        except Exception:
            pass

        as_of = _parse_date(request.query_params.get('as_of'))
        try: stmt = reports.student_statement(student_id=student_id, as_of=as_of)
        except Student.DoesNotExist: return Response({'error': 'Student not found'}, status=404)
        
        for row in stmt['rows']:
            row['charge'], row['payment'], row['date'] = str(row['charge']), str(row['payment']), str(row['date'])
        for key in ('opening_balance', 'total_charges', 'total_payments', 'closing_balance'):
            stmt[key] = str(stmt[key])
        stmt['student'] = StudentSerializer(stmt['student']).data
        return Response(stmt)


class OutstandingByStudentView(APIView):
    permission_classes = [IsAuthenticated]
    def get(self, request):
        as_of = _parse_date(request.query_params.get('as_of'))
        rows = reports.outstanding_by_student(as_of=as_of)
        for row in rows: row['balance'] = str(row['balance'])
        return Response(rows)


class OutstandingByClassView(APIView):
    permission_classes = [IsAuthenticated]
    def get(self, request):
        as_of = _parse_date(request.query_params.get('as_of'))
        rows = reports.outstanding_by_class(as_of=as_of)
        for row in rows: row['total'] = str(row['total'])
        return Response(rows)


class FeeCollectionView(APIView):
    permission_classes = [IsAuthenticated]
    def get(self, request):
        start, end = _parse_date(request.query_params.get('start')), _parse_date(request.query_params.get('end'))
        if not start or not end: return Response({'error': 'start and end required'}, status=400)
        fc = reports.fee_collection(start=start, end=end)
        fc['by_method'] = {k: str(v) for k, v in fc['by_method'].items()}
        fc['total'], fc['start'], fc['end'] = str(fc['total']), str(fc['start']), str(fc['end'])
        return Response(fc)
@api_view(['POST'])
@permission_classes([IsAuthenticated, IsBursar])
def api_bulk_invoice(request):
    try:
        data = request.data
        count, errors = services.bulk_generate_invoices(
            school_class_id=data['school_class_id'],
            amount=data['amount'],
            description=data['description'],
            charge_date=data['charge_date'],
            posted_by=request.user.username
        )
        return Response({
            'message': f'Successfully invoiced {count} students.',
            'errors': errors
        })
    except Exception as e:
        return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)

@api_view(['POST'])
@permission_classes([IsAuthenticated, IsBursar])
def api_petty_cash(request):
    try:
        data = request.data
        entry = services.record_petty_cash_expense(
            amount=data['amount'],
            description=data['description'],
            expense_account_id=data['expense_account_id'],
            expense_date=data['expense_date'],
            posted_by=request.user.username
        )
        return Response({'message': f'Expense posted to GL as {entry.entry_number}'})
    except Exception as e:
        return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)