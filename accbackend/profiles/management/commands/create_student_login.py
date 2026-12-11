# ============================================================
# Create a login for one student.
#   Username: "first_name last_name" (as saved in Student)
#   Password: admission_number
# ============================================================

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from myapp.models import Student
from profiles.models import UserProfile


class Command(BaseCommand):
    help = 'Create a login for one student. Username = "first last", password = admission_number.'

    def add_arguments(self, parser):
        parser.add_argument('admission_number', type=str)

    def handle(self, *args, **options):
        adm = options['admission_number'].strip()
        try:
            student = Student.objects.get(admission_number=adm)
        except Student.DoesNotExist:
            raise CommandError(f'Student {adm} not found.')

        full_name = f'{student.first_name} {student.last_name}'.strip()
        username = full_name.lower()

        if User.objects.filter(username=username).exists():
            raise CommandError(
                f'Username "{username}" already exists. '
                f'Either delete that user or rename it.'
            )

        with transaction.atomic():
            user = User.objects.create_user(
                username=username,
                password=student.admission_number,
            )
            # Signal creates profile, but we set role/student explicitly
            profile, _ = UserProfile.objects.get_or_create(user=user)
            profile.role = 'STUDENT'
            profile.student = student
            profile.must_change_password = True
            profile.save()

        self.stdout.write(self.style.SUCCESS(
            f'Created login for {student.admission_number}:\n'
            f'  username: {username}\n'
            f'  password: {student.admission_number}'
        ))