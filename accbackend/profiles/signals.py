# ============================================================
# Signal: create UserProfile when User is created.
# ============================================================

from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver

from myapp.models import Student
from .models import UserProfile


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_profile(sender, instance, created, raw=False, **kwargs):
    if raw:
        return
    if not created:
        return

    profile, _ = UserProfile.objects.get_or_create(user=instance)

    # Best-effort: if the username looks like a student name that
    # matches a Student record, link it now. Staff usernames (which
    # typically do not match) are unaffected.
    if not profile.student_id and instance.username:
        candidate = Student.objects.filter(
            first_name__iexact=instance.username.split(' ')[0] if ' ' in instance.username else instance.username,
        ).first()
        # We cannot reliably match on "first_name last_name" without
        # splitting, but bulk_create_student_logins will do the precise
        # match. Leave the auto-link conservative.