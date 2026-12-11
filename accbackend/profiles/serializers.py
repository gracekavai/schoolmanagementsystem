# ============================================================
# Profile serializers.
# ============================================================

from rest_framework import serializers

from .models import UserProfile


class UserProfileSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source='user.username', read_only=True)
    student_admission = serializers.CharField(
        source='student.admission_number', read_only=True, allow_null=True,
    )

    class Meta:
        model = UserProfile
        fields = (
            'id', 'username', 'role', 'student', 'student_admission',
            'phone', 'must_change_password',
        )
        read_only_fields = fields


class LoginResponseSerializer(serializers.Serializer):
    """Response shape returned by /api/auth/login/ and /api/auth/me/."""
    id = serializers.IntegerField()
    username = serializers.CharField()
    role = serializers.CharField()
    student_ids = serializers.ListField(child=serializers.IntegerField())
    must_change_password = serializers.BooleanField()