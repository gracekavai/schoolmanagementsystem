# ============================================================
# Create one Django Group per role. Groups are used by the
# permission classes and by the admin's user list filtering.
# Idempotent.
# ============================================================

from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand

from profiles.permissions import ROLE_GROUPS


class Command(BaseCommand):
    help = 'Create the role groups (Students, Parents, Teachers, …).'

    def handle(self, *args, **options):
        created = 0
        for role, group_name in ROLE_GROUPS.items():
            _, made = Group.objects.get_or_create(name=group_name)
            if made:
                created += 1
        self.stdout.write(self.style.SUCCESS(
            f'Created {created} group(s); '
            f'{Group.objects.count()} group(s) exist in total.'
        ))