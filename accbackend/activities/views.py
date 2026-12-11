from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from .models import Activity, ImprestAdvance, ExpenseReceipt
from .serializers import ActivitySerializer, ImprestAdvanceSerializer, ExpenseReceiptSerializer
from . import services
from profiles.permissions import IsBursar

class ActivityViewSet(viewsets.ModelViewSet):
    queryset = Activity.objects.all()
    serializer_class = ActivitySerializer
    permission_classes = [IsAuthenticated, IsBursar]

class ImprestAdvanceViewSet(viewsets.ModelViewSet):
    queryset = ImprestAdvance.objects.all()
    serializer_class = ImprestAdvanceSerializer
    permission_classes = [IsAuthenticated, IsBursar]

    @action(detail=True, methods=['post'])
    def issue(self, request, pk=None):
        """Issue the money to the staff member (Posts to GL)."""
        try:
            services.issue_advance(pk, request.user.username)
            return Response({'message': 'Advance issued and posted to GL.'})
        except Exception as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=True, methods=['post'])
    def settle(self, request, pk=None):
        """Settle the advance after receipts are entered (Posts to GL)."""
        try:
            services.settle_advance(pk, request.user.username)
            return Response({'message': 'Advance settled and posted to GL.'})
        except Exception as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)

class ExpenseReceiptViewSet(viewsets.ModelViewSet):
    queryset = ExpenseReceipt.objects.all()
    serializer_class = ExpenseReceiptSerializer
    permission_classes = [IsAuthenticated, IsBursar]