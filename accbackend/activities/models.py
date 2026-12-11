from django.db import models
from django.utils import timezone
from myapp.models import JournalEntry

class Activity(models.Model):
    ACTIVITY_TYPES = [
        ('TRIP', 'School Trip'),
        ('GAMES', 'Sports/Games'),
        ('PRAYER', 'Prayer Day'),
        ('OTHER', 'Other Activity'),
    ]
    name = models.CharField(max_length=200)
    activity_type = models.CharField(max_length=20, choices=ACTIVITY_TYPES)
    date = models.DateField(default=timezone.localdate)
    
    def __str__(self):
        return f"{self.name} ({self.get_activity_type_display()})"

class ImprestAdvance(models.Model):
    """Money given to a staff member to spend on an activity."""
    STATUS = [
        ('OPEN', 'Open (Owed by Staff)'),
        ('SETTLED', 'Settled'),
        ('REVERSED', 'Reversed'),
    ]
    
    activity = models.ForeignKey(Activity, on_delete=models.PROTECT, related_name='advances')
    staff_name = models.CharField(max_length=150)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    issue_date = models.DateField(default=timezone.localdate)
    status = models.CharField(max_length=15, choices=STATUS, default='OPEN')
    
    journal_entry = models.ForeignKey(JournalEntry, on_delete=models.PROTECT, null=True, blank=True)

    def __str__(self):
        return f"{self.staff_name} - {self.activity.name} - KSh {self.amount}"

class ExpenseReceipt(models.Model):
    """A receipt submitted by the staff member after the activity."""
    advance = models.ForeignKey(ImprestAdvance, on_delete=models.PROTECT, related_name='receipts')
    description = models.CharField(max_length=200)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    receipt_date = models.DateField(default=timezone.localdate)