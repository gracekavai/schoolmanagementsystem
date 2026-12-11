# ============================================================
# Student portal — fees only.
# ============================================================
# A student (or parent) can read:
#   - their own profile + balance
#   - their own fee statement (charges, payments, running balance)
#   - their own payment history
#   - their own outstanding amount (for dashboard tile)
#
# They cannot see anyone else's data even by guessing URLs.
# ============================================================

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from myapp import reports
from myapp.models import FeePayment, Student
from myapp.models import FeePayment, FeeStructure, Student
from myapp.serializers import FeePaymentSerializer, StudentSerializer

from .permissions import IsStudentSelf, linked_student_ids, user_role


def _require_student_profile(request):
    """
    Return (student, error_response).
    If the logged-in user has no linked student, return a 403.
    """
    ids = linked_student_ids(request.user)
    if not ids:
        return None, Response(
            {'error': 'This account is not linked to a student.'},
            status=status.HTTP_403_FORBIDDEN,
        )
    return Student.objects.get(pk=ids[0]), None


class PortalMeView(APIView):
    """GET /api/portal/me/ — own profile + balance."""
    permission_classes = [IsAuthenticated, IsStudentSelf]

    def get(self, request):
        student, err = _require_student_profile(request)
        if err:
            return err
        return Response({
            'student': StudentSerializer(student).data,
            'balance': str(student.balance),
            'role': user_role(request.user),
        })


class PortalStatementView(APIView):
    """GET /api/portal/me/statement/ — own fee statement."""
    permission_classes = [IsAuthenticated, IsStudentSelf]

    def get(self, request):
        student, err = _require_student_profile(request)
        if err:
            return err
        stmt = reports.student_statement(student_id=student.pk)
        for row in stmt['rows']:
            row['charge'] = str(row['charge'])
            row['payment'] = str(row['payment'])
            row['date'] = str(row['date'])
        for key in ('opening_balance', 'total_charges',
                    'total_payments', 'closing_balance'):
            stmt[key] = str(stmt[key])
        stmt['student'] = StudentSerializer(stmt['student']).data
        return Response(stmt)


class PortalPaymentsView(APIView):
    """GET /api/portal/me/payments/ — own payment history."""
    permission_classes = [IsAuthenticated, IsStudentSelf]

    def get(self, request):
        student, err = _require_student_profile(request)
        if err:
            return err
        qs = FeePayment.objects.filter(student=student).order_by(
            '-payment_date', '-id',
        )
        return Response(FeePaymentSerializer(qs, many=True).data)


class PortalOutstandingView(APIView):
    """GET /api/portal/me/outstanding/ — single number for a dashboard tile."""
    permission_classes = [IsAuthenticated, IsStudentSelf]

    def get(self, request):
        student, err = _require_student_profile(request)
        if err:
            return err
        return Response({
            'admission_number': student.admission_number,
            'balance': str(student.balance),
            'status': (
                'CLEARED' if student.balance == 0
                else 'OWED' if student.balance > 0
                else 'CREDIT'
            ),
        })
    from myapp.models import FeeStructure
class PortalFeeStructureView(APIView):
    """GET /api/portal/me/fee-structure/ — the fee structure for this student's grade."""
    permission_classes = [IsAuthenticated, IsStudentSelf]

    def get(self, request):
        student, err = _require_student_profile(request)
        if err:
            return err

        # Find the fee structure for the student's grade (e.g., Grade 10)
        # We assume the most recent academic year is the active one
        structure = FeeStructure.objects.filter(
            grade=student.school_class.grade
        ).order_by('-academic_year').first()

        if not structure:
            return Response(
                {'error': 'No fee structure has been published for your grade yet.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        return Response({
            'grade': student.school_class.grade,
            'academic_year': structure.academic_year,
            'amount': str(structure.amount),
        })