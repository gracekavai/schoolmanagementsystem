from decimal import Decimal

from django.db import transaction
from rest_framework import serializers
from .models import Supplier, Item, PurchaseOrder, POLine, GoodsReceivedNote, StockIssue

class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        fields = '__all__'

class ItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = Item
        fields = '__all__'

class POLineSerializer(serializers.ModelSerializer):
    item_name = serializers.CharField(source='item.name', read_only=True)
    unit_of_measure = serializers.CharField(source='item.unit_of_measure', read_only=True)
    quantity = serializers.IntegerField(min_value=1)
    unit_price = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal('0.00'))

    class Meta:
        model = POLine
        fields = (
            'id', 'item', 'item_name', 'unit_of_measure', 'quantity',
            'unit_price', 'line_total',
        )
        read_only_fields = ('id', 'item_name', 'unit_of_measure', 'line_total')

    def validate_item(self, item):
        if not item.is_active:
            raise serializers.ValidationError('Select an active inventory item.')
        return item

class PurchaseOrderSerializer(serializers.ModelSerializer):
    order_number = serializers.CharField(required=False, allow_blank=True, max_length=50)
    supplier_name = serializers.CharField(source='supplier.name', read_only=True)
    lines = POLineSerializer(many=True)

    class Meta:
        model = PurchaseOrder
        fields = (
            'id', 'order_number', 'supplier', 'supplier_name', 'order_date',
            'status', 'total_amount', 'created_by', 'lines',
        )
        read_only_fields = ('id', 'status', 'total_amount', 'created_by')

    def validate_supplier(self, supplier):
        if not supplier.is_active:
            raise serializers.ValidationError('Select an active supplier.')
        return supplier

    def validate_lines(self, lines):
        if not lines:
            raise serializers.ValidationError('Add at least one material to the order.')
        item_ids = [line['item'].pk for line in lines]
        if len(item_ids) != len(set(item_ids)):
            raise serializers.ValidationError('Each material can only appear once on an order.')
        return lines

    def _order_total(self, lines):
        return sum(
            (line['quantity'] * line['unit_price'] for line in lines),
            Decimal('0.00'),
        )

    def _create_lines(self, purchase_order, lines):
        POLine.objects.bulk_create([
            POLine(purchase_order=purchase_order, **line)
            for line in lines
        ])

    @transaction.atomic
    def create(self, validated_data):
        lines = validated_data.pop('lines', [])
        self.validate_lines(lines)
        order_number = validated_data.pop('order_number', '').strip()
        if not order_number:
            from secrets import token_hex
            from django.utils import timezone

            while True:
                order_number = f"LPO-{timezone.localdate():%Y%m%d}-{token_hex(4).upper()}"
                if not PurchaseOrder.objects.filter(order_number=order_number).exists():
                    break

        request = self.context.get('request')
        purchase_order = PurchaseOrder.objects.create(
            **validated_data,
            order_number=order_number,
            total_amount=self._order_total(lines),
            created_by=request.user.get_username() if request else '',
        )
        self._create_lines(purchase_order, lines)
        return purchase_order

    @transaction.atomic
    def update(self, instance, validated_data):
        if instance.status != 'DRAFT':
            raise serializers.ValidationError('Only draft purchase orders can be edited.')
        lines = validated_data.pop('lines', None)
        instance = super().update(instance, validated_data)
        if lines is not None:
            self.validate_lines(lines)
            instance.lines.all().delete()
            self._create_lines(instance, lines)
            instance.total_amount = self._order_total(lines)
            instance.save(update_fields=('total_amount',))
        return instance

class StockIssueSerializer(serializers.ModelSerializer):
    item_name = serializers.CharField(source='item.name', read_only=True)
    class Meta:
        model = StockIssue
        fields = '__all__'