# ============================================================
# UMOJA SENIOR SCHOOL — API VIEWS
# ============================================================
# All financial writes go through services.py — never direct save.
# ============================================================

from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import reports, services
from .models import (
    AccountingPeriod,
    ChartOfAccount,
    FeeCharge,
    FeePayment,
    FeeStructure,
    FinancialYear,
    JournalEntry,
    PaymentMethodAccount,
    SchoolClass,
    Student,
    SystemAccountMapping,
)
from .permissions import IsBursarOrReadOnly
from .serializers import (
    AccountingPeriodSerializer,
    ChartOfAccountSerializer,
    CreateFeeChargeSerializer,
    CreateFeePaymentSerializer,
    FeeChargeSerializer,
    FeePaymentSerializer,
    FeeStructureSerializer,
    FinancialYearSerializer,
    JournalEntrySerializer,
    PaymentMethodAccountSerializer,
    SchoolClassSerializer,
    StudentSerializer,
    SystemAccountMappingSerializer,
)


# ------------------------------------------------------------
# CRUD viewsets (non-financial entities)
# ------------------------------------------------------------

class SchoolClassViewSet(viewsets.ModelViewSet):
    queryset = SchoolClass.objects.all()
    serializer_class = SchoolClassSerializer
    permission_classes = [IsAuthenticated]


class StudentViewSet(viewsets.ModelViewSet):
    queryset = Student.objects.select_related('school_class').all()
    serializer_class = StudentSerializer
    permission_classes = [IsAuthenticated]
    search_fields = ('admission_number', 'first_name', 'last_name')
    filterset_fields = ('school_class', 'is_active')


class FeeStructureViewSet(viewsets.ModelViewSet):
    queryset = FeeStructure.objects.all()
    serializer_class = FeeStructureSerializer
    permission_classes = [IsAuthenticated]
    filterset_fields = ('grade', 'academic_year')


class ChartOfAccountViewSet(viewsets.ModelViewSet):
    queryset = ChartOfAccount.objects.all()
    serializer_class = ChartOfAccountSerializer
    permission_classes = [IsAuthenticated]
    filterset_fields = ('account_type', 'is_active')


class FinancialYearViewSet(viewsets.ModelViewSet):
    queryset = FinancialYear.objects.all()
    serializer_class = FinancialYearSerializer
    permission_classes = [IsAuthenticated]
    filterset_fields = ('is_active', 'is_closed')


class AccountingPeriodViewSet(viewsets.ModelViewSet):
    queryset = AccountingPeriod.objects.select_related('financial_year').all()
    serializer_class = AccountingPeriodSerializer
    permission_classes = [IsAuthenticated]
    filterset_fields = ('financial_year', 'status')


class SystemAccountMappingViewSet(viewsets.ModelViewSet):
    queryset = SystemAccountMapping.objects.select_related('account').all()
    serializer_class = SystemAccountMappingSerializer
    permission_classes = [IsAuthenticated]


class PaymentMethodAccountViewSet(viewsets.ModelViewSet):
    queryset = PaymentMethodAccount.objects.select_related('account').all()
    serializer_class = PaymentMethodAccountSerializer
    permission_classes = [IsAuthenticated]


# ------------------------------------------------------------
# Fee charges (read + create → service; post/reverse via actions)
# ------------------------------------------------------------

class FeeChargeViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = FeeCharge.objects.select_related(
        'student', 'journal_entry', 'fee_structure',
    ).all()
    serializer_class = FeeChargeSerializer
    permission_classes = [IsAuthenticated]
    filterset_fields = ('student', 'posting_status', 'charge_date')

    @action(
        detail=False, methods=['post'],
        permission_classes=[IsAuthenticated, IsBursarOrReadOnly],
    )
    def create_and_post(self, request):
        """Create a FeeCharge and immediately post it to the GL."""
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
                charge = services.post_fee_charge(
                    fee_charge_id=charge.pk,
                    posted_by=request.user.get_username(),
                )
        except DjangoValidationError as exc:
            raise DRFValidationError(exc.messages if hasattr(exc, 'messages') else str(exc))

        return Response(
            FeeChargeSerializer(charge).data,
            status=status.HTTP_201_CREATED,
        )

    @action(
        detail=True, methods=['post'],
        permission_classes=[IsAuthenticated, IsBursarOrReadOnly],
    )
    def post_to_gl(self, request, pk=None):
        """Post a DRAFT charge that already exists."""
        charge = self.get_object()
        try:
            charge = services.post_fee_charge(
                fee_charge_id=charge.pk,
                posted_by=request.user.get_username(),
            )
        except DjangoValidationError as exc:
            raise DRFValidationError(exc.messages if hasattr(exc, 'messages') else str(exc))
        return Response(FeeChargeSerializer(charge).data)

    @action(
        detail=True, methods=['post'],
        permission_classes=[IsAuthenticated, IsBursarOrReadOnly],
    )
    def reverse(self, request, pk=None):
        charge = self.get_object()
        if not charge.journal_entry_id:
            raise DRFValidationError('Charge is not posted; nothing to reverse.')
        reason = request.data.get('reason', 'Reverse from API')
        try:
            rev = services.reverse_journal(
                journal_entry_id=charge.journal_entry_id,
                reason=reason,
                posted_by=request.user.get_username(),
            )
        except DjangoValidationError as exc:
            raise DRFValidationError(exc.messages if hasattr(exc, 'messages') else str(exc))
        charge.refresh_from_db()
        return Response({
            'charge': FeeChargeSerializer(charge).data,
            'reversal_entry': rev.entry_number,
        })


# ------------------------------------------------------------
# Fee payments
# ------------------------------------------------------------

class FeePaymentViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = FeePayment.objects.select_related(
        'student', 'journal_entry',
    ).all()
    serializer_class = FeePaymentSerializer
    permission_classes = [IsAuthenticated]
    filterset_fields = ('student', 'posting_status', 'payment_method', 'payment_date')

    @action(
        detail=False, methods=['post'],
        permission_classes=[IsAuthenticated, IsBursarOrReadOnly],
    )
    def create_and_post(self, request):
        """
        Create a FeePayment and immediately post it to the GL.

        Idempotency: if a non-empty transaction_reference is supplied,
        we derive an idempotency_key from (method, reference). A repeat
        with the same combination will be rejected at the DB level.
        """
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
                payment = services.post_fee_payment(
                    fee_payment_id=payment.pk,
                    posted_by=request.user.get_username(),
                )
        except DjangoValidationError as exc:
            raise DRFValidationError(exc.messages if hasattr(exc, 'messages') else str(exc))

        return Response(
            FeePaymentSerializer(payment).data,
            status=status.HTTP_201_CREATED,
        )

    @action(
        detail=True, methods=['post'],
        permission_classes=[IsAuthenticated, IsBursarOrReadOnly],
    )
    def reverse(self, request, pk=None):
        payment = self.get_object()
        if not payment.journal_entry_id:
            raise DRFValidationError('Payment is not posted; nothing to reverse.')
        reason = request.data.get('reason', 'Reverse from API')
        try:
            rev = services.reverse_journal(
                journal_entry_id=payment.journal_entry_id,
                reason=reason,
                posted_by=request.user.get_username(),
            )
        except DjangoValidationError as exc:
            raise DRFValidationError(exc.messages if hasattr(exc, 'messages') else str(exc))
        payment.refresh_from_db()
        return Response({
            'payment': FeePaymentSerializer(payment).data,
            'reversal_entry': rev.entry_number,
        })


# ------------------------------------------------------------
# Journal (read-only; reversals via action)
# ------------------------------------------------------------

class JournalEntryViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = JournalEntry.objects.select_related(
        'period', 'financial_year', 'reversal_of',
    ).prefetch_related('lines__account').all()
    serializer_class = JournalEntrySerializer
    permission_classes = [IsAuthenticated]
    filterset_fields = ('status', 'source_type', 'financial_year', 'entry_date')
    search_fields = ('entry_number', 'memo', 'external_reference')

    @action(
        detail=True, methods=['post'],
        permission_classes=[IsAuthenticated, IsBursarOrReadOnly],
    )
    def reverse(self, request, pk=None):
        entry = self.get_object()
        reason = request.data.get('reason', 'Reverse from API')
        try:
            rev = services.reverse_journal(
                journal_entry_id=entry.pk,
                reason=reason,
                posted_by=request.user.get_username(),
            )
        except DjangoValidationError as exc:
            raise DRFValidationError(exc.messages if hasattr(exc, 'messages') else str(exc))
        return Response(JournalEntrySerializer(rev).data)


# ------------------------------------------------------------
# Reports (read-only endpoints)
# ------------------------------------------------------------

def _parse_date(value, default=None):
    if value is None:
        return default
    if isinstance(value, date):
        return value
    return date.fromisoformat(value)


class TrialBalanceView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        as_of = _parse_date(request.query_params.get('as_of'))
        try:
            tb = reports.trial_balance(as_of=as_of)
        except ValueError as exc:
            return Response(
                {'error': str(exc)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        # Decimal → string for JSON safety
        for row in tb['rows']:
            row['debit'] = str(row['debit'])
            row['credit'] = str(row['credit'])
        tb['total_debits'] = str(tb['total_debits'])
        tb['total_credits'] = str(tb['total_credits'])
        tb['as_of'] = str(tb['as_of']) if tb['as_of'] else None
        return Response(tb)


class BalanceSheetView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        as_of = _parse_date(request.query_params.get('as_of'))
        try:
            bs = reports.balance_sheet(as_of=as_of)
        except ValueError as exc:
            return Response(
                {'error': str(exc)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        for key in ('total_assets', 'total_liabilities', 'total_equity',
                    'net_profit_for_period'):
            bs[key] = str(bs[key])
        bs['as_of'] = str(bs['as_of']) if bs['as_of'] else None
        return Response(bs)


class IncomeStatementView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        start = _parse_date(request.query_params.get('start'))
        end = _parse_date(request.query_params.get('end'))
        if not start or not end:
            return Response(
                {'error': 'start and end query params are required'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        pl = reports.income_statement(start=start, end=end)
        for key in ('total_income', 'total_expense', 'net_profit'):
            pl[key] = str(pl[key])
        for row in pl['income_rows'] + pl['expense_rows']:
            row['amount'] = str(row['amount'])
        pl['start'] = str(pl['start'])
        pl['end'] = str(pl['end'])
        return Response(pl)


class CashbookView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        start = _parse_date(request.query_params.get('start'))
        end = _parse_date(request.query_params.get('end'))
        if not start or not end:
            return Response(
                {'error': 'start and end query params are required'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        cb = reports.cashbook(start=start, end=end)
        for row in cb['rows']:
            row['receipt_in'] = str(row['receipt_in'])
            row['payment_out'] = str(row['payment_out'])
        for key in ('total_in', 'total_out', 'net'):
            cb[key] = str(cb[key])
        cb['start'] = str(cb['start'])
        cb['end'] = str(cb['end'])
        return Response(cb)


class JournalRegisterView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        start = _parse_date(request.query_params.get('start'))
        end = _parse_date(request.query_params.get('end'))
        source_type = request.query_params.get('source_type')
        jr = reports.journal_register(start=start, end=end, source_type=source_type)
        for row in jr['rows']:
            row['debits'] = str(row['debits'])
            row['credits'] = str(row['credits'])
            row['entry_date'] = str(row['entry_date'])
        return Response(jr)


class StudentStatementView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, student_id):
        as_of = _parse_date(request.query_params.get('as_of'))
        try:
            stmt = reports.student_statement(
                student_id=student_id, as_of=as_of,
            )
        except Student.DoesNotExist:
            return Response(
                {'error': 'Student not found'}, status=status.HTTP_404_NOT_FOUND,
            )
        for row in stmt['rows']:
            row['charge'] = str(row['charge'])
            row['payment'] = str(row['payment'])
            row['date'] = str(row['date'])
        for key in ('opening_balance', 'total_charges',
                    'total_payments', 'closing_balance'):
            stmt[key] = str(stmt[key])
        stmt['student'] = StudentSerializer(stmt['student']).data
        return Response(stmt)


class OutstandingByStudentView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        rows = reports.outstanding_by_student()
        for row in rows:
            row['balance'] = str(row['balance'])
        return Response(rows)


class OutstandingByClassView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        rows = reports.outstanding_by_class()
        for row in rows:
            row['total'] = str(row['total'])
        return Response(rows)


class FeeCollectionView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        start = _parse_date(request.query_params.get('start'))
        end = _parse_date(request.query_params.get('end'))
        if not start or not end:
            return Response(
                {'error': 'start and end query params are required'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        fc = reports.fee_collection(start=start, end=end)
        fc['by_method'] = {k: str(v) for k, v in fc['by_method'].items()}
        fc['total'] = str(fc['total'])
        fc['start'] = str(fc['start'])
        fc['end'] = str(fc['end'])
        return Response(fc)