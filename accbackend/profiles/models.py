# ============================================================
# UMOJA SENIOR SCHOOL — USER PROFILES AND ROLES
# ============================================================
# Every Django User has exactly one UserProfile.
# The profile carries the role and (for students/parents) the
# linked Student record.
# ============================================================

from django.conf import settings
from django.db import models


class UserProfile(models.Model):

    ROLE_CHOICES = [
        ('STUDENT', 'Student'),
        ('PARENT', 'Parent'),
        ('TEACHER', 'Teacher'),
        ('ACADEMIC_OFFICER', 'Academic Officer'),
        ('PRINCIPAL', 'Principal'),
        ('BURSAR', 'Bursar'),
        ('PROCUREMENT', 'Procurement Officer'),
        ('STORE_KEEPER', 'Store Keeper'),
        ('SCHOOL_ADMIN', 'School Administrator'),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='profile',
    )
    role = models.CharField(
        max_length=20, choices=ROLE_CHOICES, default='STUDENT', db_index=True,
    )

    # For STUDENT and PARENT roles — the student they represent.
    # Nullable for staff roles.
    # NOTE: must reference myapp.Student (Student lives in the myapp app,
    # not the profiles app).
    student = models.ForeignKey(
        'myapp.Student',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='portal_users',
    )

    phone = models.CharField(max_length=20, blank=True)

    must_change_password = models.BooleanField(
        default=True,
        help_text=(
            'Set for student logins created with the initial password. '
            'Frontend may prompt but is not required to force a change.'
        ),
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['user__username']

    def __str__(self):
        label = self.get_role_display()
        if self.student_id:
            label = f'{label} — {self.student.admission_number}'
        return f'{self.user.username} ({label})'

    # ----- Convenience -----

    def is_student(self):
        return self.role in ('STUDENT', 'PARENT')

    def is_staff_finance(self):
        return self.role in ('BURSAR',)

    def is_staff_academic(self):
        return self.role in ('TEACHER', 'ACADEMIC_OFFICER', 'PRINCIPAL')

    def is_staff_inventory(self):
        return self.role in ('PROCUREMENT', 'STORE_KEEPER')

    def is_management(self):
        return self.role in ('PRINCIPAL', 'SCHOOL_ADMIN')