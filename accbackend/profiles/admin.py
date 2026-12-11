from django.contrib import admin

from .models import UserProfile


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = (
        'user', 'role', 'student', 'must_change_password', 'created_at',
    )
    list_filter = ('role', 'must_change_password')
    search_fields = ('user__username', 'student__admission_number')
    readonly_fields = ('created_at', 'updated_at')