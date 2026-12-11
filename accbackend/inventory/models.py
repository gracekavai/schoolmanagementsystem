from decimal import Decimal
from django.db import models
from django.utils import timezone
from django.core.exceptions import ValidationError

class Supplier(models.Model):
    name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.name

class Item(models.Model):
    CATEGORY_CHOICES = [
        ('STATIONERY', 'Stationery'),
        ('BOOKS', 'Books'),
        ('FOOD', 'Food'),
        ('UNIFORM', 'Uniform'),
        ('LAB', 'Lab Equipment'),
        ('OTHER', 'Other'),
    ]
    name = models.CharField(max_length=150)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default='OTHER')
    unit_of_measure = models.CharField(max_length=20, default='Pcs') # e.g., Reams, Boxes, Kgs
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.name} ({self.unit_of_measure})"

class PurchaseOrder(models.Model):
    STATUS = [
        ('DRAFT', 'Draft'),
        ('APPROVED', 'Approved'),
        ('RECEIVED', 'Received'),
        ('CANCELLED', 'Cancelled'),
    ]
    order_number = models.CharField(max_length=50, unique=True)
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name='purchase_orders')
    order_date = models.DateField(default=timezone.localdate)
    status = models.CharField(max_length=15, choices=STATUS, default='DRAFT')
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    created_by = models.CharField(max_length=150, blank=True)

    def __str__(self):
        return f"PO-{self.order_number} - {self.supplier.name}"

class POLine(models.Model):
    purchase_order = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name='lines')
    item = models.ForeignKey(Item, on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField()
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    
    @property
    def line_total(self):
        return self.quantity * self.unit_price

class GoodsReceivedNote(models.Model):
    """When stock actually arrives, we record it here."""
    grn_number = models.CharField(max_length=50, unique=True)
    purchase_order = models.OneToOneField(PurchaseOrder, on_delete=models.PROTECT, related_name='grn')
    received_date = models.DateField(default=timezone.localdate)
    received_by = models.CharField(max_length=150, blank=True)

    def __str__(self):
        return f"GRN-{self.grn_number} for {self.purchase_order.order_number}"

class StockIssue(models.Model):
    """When we give items to a department (e.g. Chalk to teachers)."""
    issue_number = models.CharField(max_length=50, unique=True)
    item = models.ForeignKey(Item, on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField()
    department = models.CharField(max_length=100) # e.g., "Science Dept", "Admin"
    issue_date = models.DateField(default=timezone.localdate)
    issued_by = models.CharField(max_length=150, blank=True)

    def __str__(self):
        return f"ISSUE-{self.issue_number} - {self.item.name}"