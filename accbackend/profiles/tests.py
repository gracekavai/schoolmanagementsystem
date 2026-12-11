from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APITestCase

from myapp.models import SchoolClass, Student
from profiles.models import UserProfile


class StudentAdmissionLoginTests(APITestCase):
    def setUp(self):
        school_class = SchoolClass.objects.create(grade='10', stream='East')
        self.student = Student.objects.create(
            admission_number='adm/001/01',
            first_name='Mary',
            middle_name='Akinyi',
            last_name='Otieno',
            school_class=school_class,
        )
        user = get_user_model().objects.create_user(
            username='mary otieno',
            password='adm/001/01',
        )
        profile, _ = UserProfile.objects.get_or_create(user=user)
        profile.role = 'STUDENT'
        profile.student = self.student
        profile.save()

    def test_student_can_sign_in_with_saved_name_and_slash_admission_number(self):
        response = self.client.post(
            '/api/auth/login/',
            {
                'student_name': 'Mary Akinyi Otieno',
                'admission_number': 'adm/001/01',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['role'], 'STUDENT')
        self.assertEqual(response.data['student_ids'], [self.student.pk])

    def test_student_sign_in_uses_admission_number_even_if_login_was_older(self):
        profile = UserProfile.objects.get(student=self.student)
        profile.user.set_password('old-temporary-password')
        profile.user.save(update_fields=['password'])
        profile.must_change_password = False
        profile.save(update_fields=['must_change_password'])

        response = self.client.post(
            '/api/auth/login/',
            {
                'student_name': 'Mary Akinyi Otieno',
                'admission_number': 'adm/001/01',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        profile.refresh_from_db()
        profile.user.refresh_from_db()
        self.assertTrue(profile.user.check_password('adm/001/01'))

    def test_existing_admission_without_a_login_is_provisioned_on_first_sign_in(self):
        self.student.portal_users.all().delete()

        response = self.client.post(
            '/api/auth/login/',
            {
                'student_name': 'Mary Akinyi Otieno',
                'admission_number': 'adm/001/01',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        profile = UserProfile.objects.get(student=self.student, role='STUDENT')
        self.assertTrue(profile.user.check_password('adm/001/01'))

    def test_student_name_must_match_the_admission_record(self):
        response = self.client.post(
            '/api/auth/login/',
            {
                'student_name': 'Mary Otieno',
                'admission_number': 'adm/001/01',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_admission_number_must_match_including_slashes_and_digits(self):
        response = self.client.post(
            '/api/auth/login/',
            {
                'student_name': 'Mary Akinyi Otieno',
                'admission_number': 'adm/001/02',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_superuser_login_returns_access_flag(self):
        admin = get_user_model().objects.create_superuser(
            username='school-root',
            password='secure-test-password',
        )

        response = self.client.post(
            '/api/auth/login/',
            {'username': admin.username, 'password': 'secure-test-password'},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data['is_superuser'])

    def test_superuser_is_denied_student_portal_endpoints(self):
        admin = get_user_model().objects.create_superuser(
            username='school-root',
            password='secure-test-password',
        )
        profile = UserProfile.objects.get(user=admin)
        profile.role = 'STUDENT'
        profile.student = self.student
        profile.save()
        self.client.force_login(admin)

        endpoints = (
            '/api/portal/me/',
            '/api/portal/me/statement/',
            '/api/portal/me/payments/',
            '/api/portal/me/outstanding/',
            '/api/portal/me/report-card/?term_id=1',
        )
        for endpoint in endpoints:
            with self.subTest(endpoint=endpoint):
                response = self.client.get(endpoint)
                self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
