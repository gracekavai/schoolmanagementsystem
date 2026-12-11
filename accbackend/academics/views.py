import csv
import io
import calendar
from datetime import date
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from myapp.models import SchoolClass, Student
from .models import Attendance, Assessment, Mark, Grade, GradeSubject, AcademicTerm, AssessmentType
from .serializers import (
    AcademicTermSerializer,
    AssessmentSerializer,
    AssessmentTypeSerializer,
    AttendanceBulkRecordSerializer,
    AttendanceSerializer,
    GradeSubjectSerializer,
    MarkSerializer,
)
from .services import compute_term_result
from .class_results import build_class_results, import_class_results
from profiles.permissions import (
    IsStaffAcademic,
    IsStudentSelf,
    IsAcademicOfficer,
    IsPrincipal,
    linked_student_ids,
)


class AcademicTermViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = AcademicTerm.objects.select_related('financial_year').all()
    serializer_class = AcademicTermSerializer
    permission_classes = [IsAuthenticated, IsStaffAcademic]


class GradeSubjectViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = GradeSubject.objects.select_related('grade', 'subject').all()
    serializer_class = GradeSubjectSerializer
    permission_classes = [IsAuthenticated, IsStaffAcademic]


class AssessmentTypeViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = AssessmentType.objects.all()
    serializer_class = AssessmentTypeSerializer
    permission_classes = [IsAuthenticated, IsStaffAcademic]


class AssessmentViewSet(viewsets.ModelViewSet):
    """
    Allows Academic Officers/Teachers to manage exams and enter marks.
    """
    queryset = Assessment.objects.select_related(
        'academic_term__financial_year',
        'grade_subject__grade',
        'grade_subject__subject',
        'assessment_type',
    ).prefetch_related('marks__student')
    serializer_class = AssessmentSerializer
    permission_classes = [IsAuthenticated, IsStaffAcademic]

    def _eligible_students(self, assessment):
        grade_subject = assessment.grade_subject
        students = Student.objects.filter(
            is_active=True,
            school_class__grade=str(grade_subject.grade.level),
        )
        if not grade_subject.is_core:
            students = students.filter(
                subject_enrolments__grade_subject=grade_subject,
            )
        return students.distinct()

    def _save_marks(self, assessment, marks_data, username):
        if assessment.status != 'DRAFT':
            return Response(
                {'error': 'Cannot edit marks after approval.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not isinstance(marks_data, list) or not marks_data:
            return Response(
                {'error': 'Provide at least one mark to save.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        eligible_students = {
            student.pk: student for student in self._eligible_students(assessment)
        }
        validated_marks = []
        errors = []
        seen_student_ids = set()

        for index, item in enumerate(marks_data, start=1):
            if not isinstance(item, dict):
                errors.append(f'Row {index}: expected a student_id and score.')
                continue
            try:
                student_id = int(item.get('student_id'))
            except (TypeError, ValueError):
                errors.append(f'Row {index}: enter a valid student ID.')
                continue

            student = eligible_students.get(student_id)
            if student is None:
                errors.append(f'Row {index}: student is not active or not enrolled in this subject.')
                continue
            if student_id in seen_student_ids:
                errors.append(f'Row {index}: student appears more than once.')
                continue
            seen_student_ids.add(student_id)

            try:
                score = Decimal(str(item.get('score')))
            except (InvalidOperation, TypeError, ValueError):
                errors.append(f'Row {index}: enter a valid score.')
                continue

            if not score.is_finite() or score < 0 or score > assessment.max_score:
                errors.append(f'Row {index}: score must be between 0 and {assessment.max_score}.')
                continue
            if score.as_tuple().exponent < -2:
                errors.append(f'Row {index}: score may have at most 2 decimal places.')
                continue
            validated_marks.append((student, score))

        if errors:
            return Response({'error': 'Marks were not saved.', 'errors': errors}, status=status.HTTP_400_BAD_REQUEST)
        if not validated_marks:
            return Response(
                {'error': 'No valid marks were provided.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            for student, score in validated_marks:
                Mark.objects.update_or_create(
                    assessment=assessment,
                    student=student,
                    defaults={'score': score, 'entered_by': username},
                )

        return Response(
            {'message': f'Saved {len(validated_marks)} marks.'},
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=['post'])
    def enter_marks(self, request, pk=None):
        """Validate and save marks entered from the workspace."""
        assessment = self.get_object()
        return self._save_marks(
            assessment,
            request.data.get('marks'),
            request.user.get_username(),
        )

    @action(
        detail=True,
        methods=['post'],
        parser_classes=[MultiPartParser, FormParser],
    )
    def upload_marks(self, request, pk=None):
        """Upload a CSV with admission_number and score columns."""
        assessment = self.get_object()
        file_obj = request.FILES.get('file')
        if not file_obj:
            return Response({'error': 'Choose a CSV file to upload.'}, status=status.HTTP_400_BAD_REQUEST)
        if not file_obj.name.lower().endswith('.csv'):
            return Response({'error': 'The marks file must be a .csv file.'}, status=status.HTTP_400_BAD_REQUEST)
        if file_obj.size > 5 * 1024 * 1024:
            return Response({'error': 'The CSV file must be 5 MB or smaller.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            reader = csv.DictReader(io.StringIO(file_obj.read().decode('utf-8-sig')))
        except UnicodeDecodeError:
            return Response({'error': 'The CSV must use UTF-8 encoding.'}, status=status.HTTP_400_BAD_REQUEST)
        if reader.fieldnames:
            reader.fieldnames = [name.strip() if name else '' for name in reader.fieldnames]
        if not reader.fieldnames or not {'admission_number', 'score'}.issubset(reader.fieldnames):
            return Response(
                {'error': 'CSV headers must include admission_number and score.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        students_by_admission = {
            student.admission_number: student
            for student in self._eligible_students(assessment)
        }
        marks_data = []
        errors = []
        seen_admission_numbers = set()
        for row_number, row in enumerate(reader, start=2):
            admission_number = (row.get('admission_number') or '').strip()
            score = (row.get('score') or '').strip()
            if not admission_number or not score:
                errors.append(f'Row {row_number}: admission_number and score are required.')
                continue
            if admission_number in seen_admission_numbers:
                errors.append(f'Row {row_number}: duplicate admission number {admission_number}.')
                continue
            seen_admission_numbers.add(admission_number)
            student = students_by_admission.get(admission_number)
            if student is None:
                errors.append(f'Row {row_number}: {admission_number} is not active or not enrolled in this subject.')
                continue
            marks_data.append({'student_id': student.pk, 'score': score})

        if errors:
            return Response({'error': 'Marks were not saved.', 'errors': errors}, status=status.HTTP_400_BAD_REQUEST)
        return self._save_marks(assessment, marks_data, request.user.get_username())

    @action(detail=True, methods=['post'], permission_classes=[IsAuthenticated, IsAcademicOfficer])
    def approve(self, request, pk=None):
        """Officer approves the marks so the Principal can see them."""
        assessment = self.get_object()
        if assessment.status != 'DRAFT':
            return Response({"error": "Only DRAFT assessments can be approved."}, status=status.HTTP_400_BAD_REQUEST)
        
        assessment.status = 'APPROVED'
        assessment.approved_by = request.user.username
        assessment.save()
        return Response({"message": "Assessment approved. Awaiting Principal publication."})

    @action(detail=True, methods=['post'], permission_classes=[IsAuthenticated, IsPrincipal])
    def publish(self, request, pk=None):
        """Principal publishes the marks to the students."""
        assessment = self.get_object()
        if assessment.status != 'APPROVED':
            return Response({"error": "Assessment must be APPROVED by the officer before it can be published."}, status=status.HTTP_400_BAD_REQUEST)
        
        assessment.status = 'PUBLISHED'
        assessment.published_at = timezone.now()
        assessment.save()
        return Response({"message": "Assessment published to students."})


class ClassResultsView(APIView):
    parser_classes = [MultiPartParser, FormParser]

    def get_permissions(self):
        permission_class = IsAcademicOfficer if self.request.method == 'POST' else IsStaffAcademic
        return [IsAuthenticated(), permission_class()]

    def _selection(self, request):
        data = request.data if request.method == 'POST' else {}
        term_id = data.get('academic_term_id') or request.query_params.get('academic_term_id')
        grade_id = data.get('grade_id') or request.query_params.get('grade_id')
        try:
            academic_term = AcademicTerm.objects.get(pk=term_id)
            grade = Grade.objects.get(pk=grade_id)
        except (AcademicTerm.DoesNotExist, Grade.DoesNotExist, TypeError, ValueError):
            return None, None
        return academic_term, grade

    def get(self, request):
        academic_term, grade = self._selection(request)
        if academic_term is None:
            return Response(
                {'error': 'Select a valid academic term and grade.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(build_class_results(academic_term, grade))

    def post(self, request):
        academic_term, grade = self._selection(request)
        if academic_term is None:
            return Response(
                {'error': 'Select a valid academic term and grade.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        file_obj = request.FILES.get('file')
        if not file_obj:
            return Response({'error': 'Choose a class results CSV file to upload.'}, status=status.HTTP_400_BAD_REQUEST)
        result = import_class_results(
            file_obj,
            academic_term,
            grade,
            request.user.get_username(),
        )
        return Response(result, status=status.HTTP_200_OK)


class PortalReportCardViewSet(viewsets.ViewSet):
    """
    Allows a student to view their own grades.
    ONLY published assessments are shown.
    """
    permission_classes = [IsAuthenticated, IsStudentSelf]

    @action(detail=False, methods=['get'])
    def view(self, request):
        term_id = request.query_params.get('term_id')
        if not term_id:
            return Response({"error": "term_id query parameter is required."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            term = AcademicTerm.objects.get(pk=term_id)
        except AcademicTerm.DoesNotExist:
            return Response({"error": "Term not found."}, status=status.HTTP_404_NOT_FOUND)

        student = request.user.profile.student
        if not student:
            return Response({"error": "No student linked to this account."}, status=status.HTTP_403_FORBIDDEN)

        subjects = GradeSubject.objects.filter(
            grade__name__contains=student.school_class.grade
        )
        
        results = []
        for gs in subjects:
            # The student only sees the result if ALL assessments for this subject/term are PUBLISHED
            # For simplicity, we check if compute_term_result returns a score, but we only add it
            # if the assessments are published.
            
            assessments = Assessment.objects.filter(academic_term=term, grade_subject=gs)
            if not assessments.exists():
                continue
                
            # If any assessment is not published, we skip this subject entirely
            if assessments.filter(status__in=['DRAFT', 'APPROVED']).exists():
                continue

            score, letter = compute_term_result(student, term, gs)
            if score is not None:
                results.append({
                    'subject': gs.subject.name,
                    'score': str(score),
                    'grade': letter
                })

        return Response({
            'student': f"{student.first_name} {student.last_name}",
            'term_name': f"Term {term.term_number}",
            'results': results
        })


class PortalAttendanceView(APIView):
    permission_classes = [IsAuthenticated, IsStudentSelf]

    def get(self, request):
        student_ids = linked_student_ids(request.user)
        if not student_ids:
            return Response(
                {'error': 'This account is not linked to a student.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        today = timezone.localdate()
        try:
            year = int(request.query_params.get('year', today.year))
            month = int(request.query_params.get('month', today.month))
            first_day = date(year, month, 1)
            last_day = date(year, month, calendar.monthrange(year, month)[1])
        except (TypeError, ValueError):
            return Response(
                {'error': 'Provide a valid year and month.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        records = Attendance.objects.filter(
            student_id=student_ids[0],
            attendance_date__range=(first_day, last_day),
        ).order_by('attendance_date')
        return Response([
            {
                'date': record.attendance_date.isoformat(),
                'status': record.status,
                'remarks': record.remarks,
            }
            for record in records
        ])


class AttendanceViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = AttendanceSerializer
    permission_classes = [IsAuthenticated, IsAcademicOfficer]
    queryset = Attendance.objects.select_related('student', 'school_class').all()

    def get_queryset(self):
        queryset = super().get_queryset()
        date_value = self.request.query_params.get('attendance_date')
        if date_value:
            attendance_date = parse_date(date_value)
            if attendance_date is None:
                raise DRFValidationError({'attendance_date': 'Enter a valid date in YYYY-MM-DD format.'})
            queryset = queryset.filter(attendance_date=attendance_date)
        else:
            queryset = queryset.filter(attendance_date=timezone.localdate())

        class_id = self.request.query_params.get('school_class_id')
        if class_id:
            try:
                class_id = int(class_id)
            except (TypeError, ValueError):
                raise DRFValidationError({'school_class_id': 'Enter a valid class ID.'})
            queryset = queryset.filter(school_class_id=class_id)
        return queryset

    def _save_records(self, payload, username):
        serializer = AttendanceBulkRecordSerializer(data=payload)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        school_class = data['school_class']
        records = data['records']

        outside_class = [
            record['student'].admission_number
            for record in records
            if record['student'].school_class_id != school_class.pk
        ]
        if outside_class:
            raise DRFValidationError({
                'student_id': f'Students must belong to the selected class: {", ".join(outside_class)}.'
            })

        with transaction.atomic():
            for record in records:
                Attendance.objects.update_or_create(
                    student=record['student'],
                    attendance_date=data['attendance_date'],
                    defaults={
                        'school_class': school_class,
                        'status': record['status'],
                        'remarks': record.get('remarks', ''),
                        'recorded_by': username,
                    },
                )

        return Response({'message': f'Saved attendance for {len(records)} students.'})

    @action(detail=False, methods=['post'])
    def bulk_record(self, request):
        return self._save_records(request.data, request.user.get_username())

    @action(
        detail=False,
        methods=['post'],
        parser_classes=[MultiPartParser, FormParser],
    )
    def upload_csv(self, request):
        file_obj = request.FILES.get('file')
        if not file_obj:
            return Response({'error': 'Choose a CSV file to upload.'}, status=status.HTTP_400_BAD_REQUEST)
        if not file_obj.name.lower().endswith('.csv'):
            return Response({'error': 'The attendance file must be a .csv file.'}, status=status.HTTP_400_BAD_REQUEST)
        if file_obj.size > 5 * 1024 * 1024:
            return Response({'error': 'The CSV file must be 5 MB or smaller.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            reader = csv.DictReader(io.StringIO(file_obj.read().decode('utf-8-sig')))
        except UnicodeDecodeError:
            return Response({'error': 'The CSV must use UTF-8 encoding.'}, status=status.HTTP_400_BAD_REQUEST)
        if not reader.fieldnames or not {'admission_number', 'status'}.issubset(
            {name.strip() for name in reader.fieldnames if name}
        ):
            return Response(
                {'error': 'CSV headers must include admission_number and status.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            school_class = SchoolClass.objects.get(
                pk=request.data.get('school_class_id'),
            )
        except (SchoolClass.DoesNotExist, TypeError, ValueError):
            return Response({'error': 'Select a valid class.'}, status=status.HTTP_400_BAD_REQUEST)

        students_by_admission = {
            student.admission_number: student
            for student in Student.objects.filter(
                school_class=school_class,
                is_active=True,
            )
        }
        records = []
        errors = []
        seen_admission_numbers = set()
        for row_number, row in enumerate(reader, start=2):
            admission_number = (row.get('admission_number') or '').strip()
            attendance_status = (row.get('status') or '').strip().upper()
            if not admission_number or not attendance_status:
                errors.append(f'Row {row_number}: admission_number and status are required.')
                continue
            if admission_number in seen_admission_numbers:
                errors.append(f'Row {row_number}: duplicate admission number {admission_number}.')
                continue
            seen_admission_numbers.add(admission_number)
            student = students_by_admission.get(admission_number)
            if student is None:
                errors.append(f'Row {row_number}: {admission_number} is not an active student in this class.')
                continue
            records.append({
                'student_id': student.pk,
                'status': attendance_status,
                'remarks': (row.get('remarks') or '').strip(),
            })

        if errors:
            return Response({'error': 'Attendance was not saved.', 'errors': errors}, status=status.HTTP_400_BAD_REQUEST)

        payload = {
            'attendance_date': request.data.get('attendance_date'),
            'school_class_id': school_class.pk,
            'records': records,
        }
        return self._save_records(payload, request.user.get_username())