from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APITestCase

from myapp.models import FinancialYear, SchoolClass, Student
from profiles.models import UserProfile
from .models import (
    AcademicTerm,
    Assessment,
    AssessmentType,
    Grade,
    GradeScale,
    GradeSubject,
    Mark,
    StudentSubjectEnrolment,
    Subject,
)


class ClassResultsUploadTests(APITestCase):
    def setUp(self):
        self.grade = Grade.objects.create(name='Grade 10', level=10)
        self.math = Subject.objects.create(code='MATH', name='Mathematics')
        self.math_offering = GradeSubject.objects.create(
            grade=self.grade,
            subject=self.math,
            is_core=True,
        )
        self.term = AcademicTerm.objects.create(
            financial_year=FinancialYear.objects.create(
                name='FY2026',
                start_date=date(2026, 1, 1),
                end_date=date(2026, 12, 31),
                is_active=True,
            ),
            term_number=1,
            opening_date=date(2026, 1, 1),
            closing_date=date(2026, 4, 1),
        )
        self.midterm = AssessmentType.objects.create(code='MID', name='Midterm')
        self.endterm = AssessmentType.objects.create(code='END', name='Endterm')
        AssessmentType.objects.create(code='PROJ', name='Project')
        GradeScale.objects.create(letter='A', min_score=80, max_score=100)
        GradeScale.objects.create(letter='E', min_score=0, max_score=79)

        school_classes = {
            stream: SchoolClass.objects.create(grade='10', stream=stream)
            for stream in ('Red', 'Blue')
        }
        self.students = []
        for admission, first_name, stream in [
            ('ADM001', 'Amina', 'Red'),
            ('ADM002', 'Brian', 'Red'),
            ('ADM003', 'Caro', 'Blue'),
            ('ADM004', 'David', 'Blue'),
        ]:
            self.students.append(Student.objects.create(
                admission_number=admission,
                first_name=first_name,
                last_name='Student',
                school_class=school_classes[stream],
            ))

        self.officer = get_user_model().objects.create_user(
            username='results-officer',
            password='test-password',
        )
        profile = UserProfile.objects.get(user=self.officer)
        profile.role = 'ACADEMIC_OFFICER'
        profile.save(update_fields=('role', 'updated_at'))
        self.client.force_login(self.officer)

    def _upload(self, csv_text):
        return self.client.post(
            '/api/academics/class-results/',
            {
                'academic_term_id': self.term.pk,
                'grade_id': self.grade.pk,
                'file': SimpleUploadedFile(
                    'grade-10-results.csv',
                    csv_text.encode('utf-8'),
                    content_type='text/csv',
                ),
            },
            format='multipart',
        )

    def test_academics_workspace_data_endpoints_load_for_officer(self):
        paths = [
            '/api/auth/me/',
            '/api/academics/assessments/',
            '/api/academics/terms/',
            '/api/academics/grade-subjects/',
            '/api/academics/assessment-types/',
            '/api/students/',
            f'/api/academics/attendance/?attendance_date=2026-12-10&school_class_id={self.students[0].school_class_id}',
        ]

        for path in paths:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200, getattr(response, 'data', None))

    def test_teacher_can_manually_enter_marks_for_a_named_student(self):
        teacher = get_user_model().objects.create_user(
            username='class-teacher',
            password='test-password',
        )
        profile = UserProfile.objects.get(user=teacher)
        profile.role = 'TEACHER'
        profile.save(update_fields=('role', 'updated_at'))
        self.client.force_login(teacher)
        assessment = Assessment.objects.create(
            academic_term=self.term,
            grade_subject=self.math_offering,
            assessment_type=self.midterm,
            max_score=Decimal('100.00'),
        )

        response = self.client.post(
            f'/api/academics/assessments/{assessment.pk}/enter_marks/',
            {'marks': [{'student_id': self.students[0].pk, 'score': '87.5'}]},
            format='json',
        )

        self.assertEqual(response.status_code, 200, response.data)
        mark = Mark.objects.get(assessment=assessment, student=self.students[0])
        self.assertEqual(mark.score, Decimal('87.50'))
        self.assertEqual(mark.entered_by, teacher.username)

    def test_student_list_includes_elective_subject_enrolments_for_marks_entry(self):
        art = Subject.objects.create(code='ART', name='Art')
        art_offering = GradeSubject.objects.create(
            grade=self.grade,
            subject=art,
            is_core=False,
        )
        StudentSubjectEnrolment.objects.create(
            student=self.students[0],
            grade_subject=art_offering,
        )

        response = self.client.get('/api/students/')

        self.assertEqual(response.status_code, 200)
        students_by_id = {row['id']: row for row in response.data}
        self.assertEqual(
            students_by_id[self.students[0].pk]['subject_enrolment_ids'],
            [art_offering.pk],
        )
        self.assertEqual(
            students_by_id[self.students[1].pk]['subject_enrolment_ids'],
            [],
        )

    def test_upload_saves_subject_marks_and_returns_overall_subject_and_stream_ranks(self):
        response = self._upload(
            'admission_number,student_name,stream,MATH_MID,MATH_END\n'
            'ADM001,Amina Student,Red,90,90\n'
            'ADM002,Brian Student,Red,80,80\n'
            'ADM003,Caro Student,Blue,100,100\n'
            'ADM004,David Student,Blue,60,60\n'
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['marks_count'], 8)
        self.assertEqual(Mark.objects.count(), 8)
        self.assertEqual(Assessment.objects.count(), 2)

        report = self.client.get(
            f'/api/academics/class-results/?academic_term_id={self.term.pk}&grade_id={self.grade.pk}'
        )
        self.assertEqual(report.status_code, 200, report.data)
        results_by_admission = {
            row['admission_number']: row for row in report.data['results']
        }
        self.assertEqual(results_by_admission['ADM003']['overall_rank'], 1)
        self.assertEqual(results_by_admission['ADM003']['average_grade'], 'A')
        self.assertEqual(results_by_admission['ADM003']['stream_rank'], 1)
        self.assertEqual(results_by_admission['ADM001']['overall_rank'], 2)
        self.assertEqual(results_by_admission['ADM001']['stream_rank'], 1)
        self.assertEqual(results_by_admission['ADM004']['stream_rank'], 2)
        subject_rows = report.data['subject_rankings'][0]['rows']
        self.assertEqual(subject_rows[0]['admission_number'], 'ADM003')
        self.assertEqual(subject_rows[0]['rank'], 1)
        self.assertEqual(Decimal(subject_rows[0]['score']), Decimal('100.00'))

    def test_invalid_class_csv_saves_no_assessments_or_marks(self):
        response = self._upload(
            'admission_number,MATH_MID,MATH_END\n'
            'ADM001,90,90\n'
            'UNKNOWN,80,80\n'
            'ADM003,70,70\n'
            'ADM004,60,60\n'
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(Assessment.objects.count(), 0)
        self.assertEqual(Mark.objects.count(), 0)

    def test_reupload_updates_existing_marks_without_duplicate_rows(self):
        first_upload = (
            'admission_number,MATH_MID,MATH_END\n'
            'ADM001,90,90\n'
            'ADM002,80,80\n'
            'ADM003,100,100\n'
            'ADM004,60,60\n'
        )
        second_upload = first_upload.replace('ADM001,90,90', 'ADM001,95,95')

        self.assertEqual(self._upload(first_upload).status_code, 200)
        response = self._upload(second_upload)

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(Mark.objects.count(), 8)
        self.assertEqual(
            Mark.objects.get(assessment__assessment_type=self.midterm, student=self.students[0]).score,
            Decimal('95.00'),
        )

    def test_project_elective_scores_use_weighting_and_skip_unenrolled_students(self):
        art = Subject.objects.create(code='ART', name='Art', allows_project=True)
        art_offering = GradeSubject.objects.create(
            grade=self.grade,
            subject=art,
            is_core=False,
        )
        StudentSubjectEnrolment.objects.create(
            student=self.students[0],
            grade_subject=art_offering,
        )

        response = self._upload(
            'admission_number,student_name,stream,MATH_MID,MATH_END,ART_MID,ART_END,ART_PROJ\n'
            'ADM001,Amina Student,Red,90,90,70,80,90\n'
            'ADM002,Brian Student,Red,80,80,,,\n'
            'ADM003,Caro Student,Blue,100,100,,,\n'
            'ADM004,David Student,Blue,60,60,,,\n'
        )

        self.assertEqual(response.status_code, 200, response.data)
        report = self.client.get(
            f'/api/academics/class-results/?academic_term_id={self.term.pk}&grade_id={self.grade.pk}'
        )
        self.assertEqual(report.status_code, 200, report.data)
        student_result = next(
            row for row in report.data['results']
            if row['admission_number'] == 'ADM001'
        )
        self.assertEqual(student_result['average_score'], '84.00')
        self.assertEqual(student_result['average_grade'], 'A')
        art_ranking = next(
            row for row in report.data['subject_rankings']
            if row['subject_code'] == 'ART'
        )
        self.assertEqual(len(art_ranking['rows']), 1)
        self.assertEqual(art_ranking['rows'][0]['score'], '78.00')
