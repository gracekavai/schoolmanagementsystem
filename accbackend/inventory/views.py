from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from profiles.permissions import IsStoresStaff
from .models import Supplier, Item, PurchaseOrder, GoodsReceivedNote, StockIssue
from .serializers import *
from . import services

class SupplierViewSet(viewsets.ModelViewSet):
    queryset = Supplier.objects.all()
    serializer_class = SupplierSerializer
    permission_classes = [IsStoresStaff]

class ItemViewSet(viewsets.ModelViewSet):
    queryset = Item.objects.all()
    serializer_class = ItemSerializer
    permission_classes = [IsStoresStaff]

class PurchaseOrderViewSet(viewsets.ModelViewSet):
    queryset = PurchaseOrder.objects.select_related('supplier').prefetch_related('lines__item')
    serializer_class = PurchaseOrderSerializer
    permission_classes = [IsStoresStaff]

class StockIssueViewSet(viewsets.ModelViewSet):
    queryset = StockIssue.objects.all()
    serializer_class = StockIssueSerializer
    permission_classes = [IsStoresStaff]

    @action(detail=True, methods=['post'])
    def post_to_gl(self, request, pk=None):
        issue = self.get_object()
        try:
            services.post_stock_issue(issue.pk, request.user.username)
            return Response({"message": "Stock issue posted to Expenses."})
        except Exception as e:
            return Response({"error": str(e)}, status=400)