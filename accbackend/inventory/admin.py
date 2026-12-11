from django.contrib import admin
from .models import Supplier, Item, PurchaseOrder, POLine, GoodsReceivedNote, StockIssue

class POLineInline(admin.TabularInline):
    model = POLine
    extra = 1

@admin.register(PurchaseOrder)
class PurchaseOrderAdmin(admin.ModelAdmin):
    list_display = ('order_number', 'supplier', 'status', 'total_amount')
    inlines = [POLineInline]

admin.site.register(Supplier)
admin.site.register(Item)
admin.site.register(GoodsReceivedNote)
admin.site.register(StockIssue)