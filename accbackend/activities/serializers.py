from rest_framework import serializers
from .models import Activity, ImprestAdvance, ExpenseReceipt

class ActivitySerializer(serializers.ModelSerializer):
    class Meta:
        model = Activity
        fields = '__all__'

class ExpenseReceiptSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExpenseReceipt
        fields = '__all__'

class ImprestAdvanceSerializer(serializers.ModelSerializer):
    activity_name = serializers.CharField(source='activity.name', read_only=True)
    receipts = ExpenseReceiptSerializer(many=True, read_only=True)
    
    class Meta:
        model = ImprestAdvance
        fields = '__all__'