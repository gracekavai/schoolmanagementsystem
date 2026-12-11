from django.core.management.base import BaseCommand
from academics.models import GradeScale, AssessmentType

class Command(BaseCommand):
    help = 'Seed the KCSE grade scale and assessment types.'

    def handle(self, *args, **kwargs):
        # 1. Grade Scale (KCSE)
        scales = [
            ('A', 80, 100), ('A-', 75, 79), ('B+', 70, 74), ('B', 65, 69),
            ('B-', 60, 64), ('C+', 55, 59), ('C', 50, 54), ('C-', 45, 49),
            ('D+', 40, 44), ('D', 35, 39), ('D-', 30, 34), ('E', 0, 29)
        ]
        for letter, min_s, max_s in scales:
            GradeScale.objects.get_or_create(
                letter=letter, 
                defaults={'min_score': min_s, 'max_score': max_s}
            )
        
        # 2. Assessment Types
        types = [
            ('MID', 'Midterm Exam'),
            ('END', 'Endterm Exam'),
            ('PROJ', 'Project')
        ]
        for code, name in types:
            AssessmentType.objects.get_or_create(
                code=code, 
                defaults={'name': name}
            )

        self.stdout.write(self.style.SUCCESS('Seeded grade scale and assessment types.'))