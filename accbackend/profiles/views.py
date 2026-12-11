# ============================================================
# Auth views: login and me.
# ============================================================

from django.contrib.auth import authenticate, get_user_model, login as django_login, logout as django_logout
from django.db import transaction
from django.views.decorators.csrf import csrf_exempt, ensure_csrf_cookie
from django.utils.decorators import method_decorator

from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from myapp.models import Student

from .models import UserProfile
from .serializers import UserProfileSerializer

User = get_user_model()


@method_decorator(ensure_csrf_cookie, name='dispatch')
class LoginView(APIView):
    """
    POST /api/auth/login/  staff: { "username": "...", "password": "..." }
    Students: { "student_name": "...", "admission_number": "..." }
    Returns the user's role and linked student IDs.
    On success, a session cookie is set.
    """
    permission_classes = [AllowAny]

    def post(self, request):
        student_name = ' '.join((request.data.get('student_name') or '').split()).casefold()
        admission_number = (request.data.get('admission_number') or '').strip()

        if student_name or admission_number:
            if not student_name or not admission_number:
                return Response(
                    {'error': 'student_name and admission_number are required'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            student = Student.objects.filter(
                admission_number__iexact=admission_number,
                is_active=True,
            ).first()
            if student is None:
                user = None
            else:
                saved_name = ' '.join(
                    ' '.join((student.first_name, student.middle_name, student.last_name)).split()
                ).casefold()
                profile = UserProfile.objects.filter(
                    student=student,
                    role__in=('STUDENT', 'PARENT'),
                ).select_related('user').first()
                user = None
                if student_name == saved_name:
                    if profile is None:
                        with transaction.atomic():
                            student = Student.objects.select_for_update().get(pk=student.pk)
                            profile = UserProfile.objects.filter(
                                student=student,
                                role__in=('STUDENT', 'PARENT'),
                            ).select_related('user').first()
                            if profile is None:
                                full_name = ' '.join(
                                    ' '.join((student.first_name, student.last_name)).split()
                                )
                                username = full_name.casefold()[:120]
                                if User.objects.filter(username__iexact=username).exists():
                                    base_username = f'{full_name.casefold()[:90]} {admission_number.casefold()}'
                                    username = base_username[:150]
                                    suffix = 2
                                    while User.objects.filter(username__iexact=username).exists():
                                        suffix_text = f' {suffix}'
                                        username = f'{base_username[:150 - len(suffix_text)]}{suffix_text}'
                                        suffix += 1
                                student_user = User.objects.create_user(
                                    username=username,
                                    password=admission_number,
                                )
                                profile, _ = UserProfile.objects.get_or_create(user=student_user)
                                profile.role = 'STUDENT'
                                profile.student = student
                                profile.must_change_password = True
                                profile.save(update_fields=('role', 'student', 'must_change_password', 'updated_at'))
                    if not profile.user.is_superuser:
                        # Student sign-in credentials are the saved name and admission number.
                        if not profile.user.check_password(admission_number):
                            profile.user.set_password(admission_number)
                            profile.user.save(update_fields=('password',))
                        user = authenticate(
                            request,
                            username=profile.user.get_username(),
                            password=admission_number,
                        )
        else:
            username = (request.data.get('username') or '').strip()
            password = request.data.get('password') or ''
            if not username or not password:
                return Response(
                    {'error': 'username and password are required'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            user = authenticate(request, username=username, password=password)

        if user is None:
            return Response(
                {'error': 'Invalid credentials'},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        django_login(request, user)

        profile, _ = UserProfile.objects.get_or_create(user=user)
        return Response({
            'id': user.id,
            'username': user.username,
            'role': profile.role,
            'student_ids': [profile.student_id] if profile.student_id else [],
            'must_change_password': profile.must_change_password,
            'is_superuser': user.is_superuser,
        })


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        django_logout(request)
        return Response({'ok': True})


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        return Response({
            'id': request.user.id,
            'username': request.user.username,
            'role': profile.role,
            'student_ids': [profile.student_id] if profile.student_id else [],
            'must_change_password': profile.must_change_password,
            'is_superuser': request.user.is_superuser,
        })


class ChangePasswordView(APIView):
    """
    POST /api/auth/change-password/
    { "current_password": "...", "new_password": "..." }
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        current = request.data.get('current_password') or ''
        new = request.data.get('new_password') or ''
        if not request.user.check_password(current):
            return Response(
                {'error': 'Current password is incorrect'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(new) < 6:
            return Response(
                {'error': 'New password must be at least 6 characters'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        request.user.set_password(new)
        request.user.save()
        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        profile.must_change_password = False
        profile.save(update_fields=['must_change_password'])
        return Response({'ok': True})