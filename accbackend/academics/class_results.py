import csv
import io
from collections import defaultdict
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from myapp.models import Student
from .models import (
    Assessment,
    AssessmentType,
    GradeScale,
    GradeSubject,
    Mark,
    StudentSubjectEnrolment,
)
from .services import compute_letter_grade, compute_term_result_from_assessments


ASSESSMENT_CODES = ('MID', 'END', 'PROJ')
OPTIONAL_COLUMNS = {'STUDENT_NAME', 'STREAM'}


def _assessment_specs(grade_subjects, assessment_types):
    specs = []
    for grade_subject in grade_subjects:
        codes = ('MID', 'END', 'PROJ') if grade_subject.subject.allows_project else ('MID', 'END')
        for code in codes:
            assessment_type = assessment_types.get(code)
            if assessment_type is None:
                raise ValidationError({
                    'assessment_type': f'Configure the {code} assessment type before uploading results.',
                })
            specs.append((grade_subject, assessment_type))
    return specs


def import_class_results(file_obj, academic_term, grade, username):
    if not file_obj.name.lower().endswith('.csv'):
        raise ValidationError({'file': 'The results file must be a .csv file.'})
    if file_obj.size > 5 * 1024 * 1024:
        raise ValidationError({'file': 'The CSV file must be 5 MB or smaller.'})
    try:
        content = file_obj.read().decode('utf-8-sig')
    except UnicodeDecodeError as error:
        raise ValidationError({'file': 'The CSV file must use UTF-8 encoding.'}) from error

    reader = csv.DictReader(io.StringIO(content))
    if not reader.fieldnames:
        raise ValidationError({'file': 'The CSV file must include a header row.'})
    headers = [header.strip().upper() if header else '' for header in reader.fieldnames]
    if len(headers) != len(set(headers)):
        raise ValidationError({'file': 'The CSV contains duplicate column headers.'})
    reader.fieldnames = headers

    grade_subjects = list(
        GradeSubject.objects.filter(grade=grade)
        .select_related('grade', 'subject')
        .order_by('subject__code')
    )
    if not grade_subjects:
        raise ValidationError({'grade_id': 'No subjects are configured for this grade.'})

    assessment_types = {
        assessment_type.code: assessment_type
        for assessment_type in AssessmentType.objects.filter(code__in=ASSESSMENT_CODES)
    }
    specs = _assessment_specs(grade_subjects, assessment_types)
    expected_headers = {'ADMISSION_NUMBER'}
    expected_headers.update(
        f'{grade_subject.subject.code}_{assessment_type.code}'
        for grade_subject, assessment_type in specs
    )
    missing_headers = sorted(expected_headers - set(headers))
    unknown_headers = sorted(set(headers) - expected_headers - OPTIONAL_COLUMNS)
    if missing_headers or unknown_headers:
        errors = []
        if missing_headers:
            errors.append(f'Missing columns: {", ".join(missing_headers)}.')
        if unknown_headers:
            errors.append(f'Unknown columns: {", ".join(unknown_headers)}.')
        raise ValidationError({'file': errors})

    students = list(
        Student.objects.filter(
            is_active=True,
            school_class__grade=str(grade.level),
        ).select_related('school_class').order_by('admission_number')
    )
    if not students:
        raise ValidationError({'grade_id': 'There are no active students in this grade.'})
    students_by_admission = {student.admission_number: student for student in students}
    enrolled_pairs = set(
        StudentSubjectEnrolment.objects.filter(
            student__in=students,
            grade_subject__in=grade_subjects,
        ).values_list('student_id', 'grade_subject_id')
    )

    spec_keys = {(subject.pk, assessment_type.pk) for subject, assessment_type in specs}
    existing_assessments = {
        (assessment.grade_subject_id, assessment.assessment_type_id): assessment
        for assessment in Assessment.objects.filter(
            academic_term=academic_term,
            grade_subject__in=grade_subjects,
            assessment_type__in=[assessment_type for _, assessment_type in specs],
        ).select_related('assessment_type')
    }
    locked_assessments = [
        assessment
        for key, assessment in existing_assessments.items()
        if key in spec_keys and assessment.status != 'DRAFT'
    ]
    if locked_assessments:
        names = ', '.join(
            f'{item.grade_subject.subject.code}_{item.assessment_type.code}'
            for item in locked_assessments
        )
        raise ValidationError({
            'file': f'Results cannot be changed because these assessments are not drafts: {names}.',
        })

    parsed_marks = []
    errors = []
    seen_admissions = set()
    for row_number, row in enumerate(reader, start=2):
        if None in row and any(str(value or '').strip() for value in row[None]):
            errors.append(f'Row {row_number}: there are more values than CSV headers.')
            continue
        if not any(str(value or '').strip() for value in row.values()):
            continue
        admission_number = (row.get('ADMISSION_NUMBER') or '').strip()
        if not admission_number:
            errors.append(f'Row {row_number}: admission_number is required.')
            continue
        if admission_number in seen_admissions:
            errors.append(f'Row {row_number}: duplicate admission number {admission_number}.')
            continue
        seen_admissions.add(admission_number)
        student = students_by_admission.get(admission_number)
        if student is None:
            errors.append(f'Row {row_number}: {admission_number} is not an active student in this grade.')
            continue

        for grade_subject, assessment_type in specs:
            column = f'{grade_subject.subject.code}_{assessment_type.code}'
            raw_score = (row.get(column) or '').strip()
            is_enrolled = (
                grade_subject.is_core
                or (student.pk, grade_subject.pk) in enrolled_pairs
            )
            if not is_enrolled:
                if raw_score:
                    errors.append(
                        f'Row {row_number}: {admission_number} is not enrolled in '
                        f'{grade_subject.subject.code}; leave {column} blank.'
                    )
                continue
            try:
                score = Decimal(raw_score) if raw_score else Decimal('0.00')
            except (InvalidOperation, TypeError, ValueError):
                errors.append(f'Row {row_number}: {column} must be a number.')
                continue
            if not score.is_finite() or score < 0:
                errors.append(f'Row {row_number}: {column} must be zero or higher.')
                continue
            if score.as_tuple().exponent < -2:
                errors.append(f'Row {row_number}: {column} may have at most 2 decimal places.')
                continue
            key = (grade_subject.pk, assessment_type.pk)
            assessment = existing_assessments.get(key)
            max_score = assessment.max_score if assessment else Decimal('100.00')
            if score > max_score:
                errors.append(f'Row {row_number}: {column} cannot exceed {max_score}.')
                continue
            parsed_marks.append((student, grade_subject, assessment_type, score))

    missing_admissions = sorted(set(students_by_admission) - seen_admissions)
    if missing_admissions:
        preview = ', '.join(missing_admissions[:10])
        suffix = '…' if len(missing_admissions) > 10 else ''
        errors.append(f'Include every active student in the grade. Missing: {preview}{suffix}.')
    if errors:
        raise ValidationError({'file': errors[:50]})
    if not parsed_marks:
        raise ValidationError({'file': 'The CSV contains no marks for eligible students.'})

    with transaction.atomic():
        assessments_by_key = {}
        for grade_subject, assessment_type in specs:
            key = (grade_subject.pk, assessment_type.pk)
            assessment = existing_assessments.get(key)
            if assessment is None:
                assessment = Assessment.objects.create(
                    academic_term=academic_term,
                    grade_subject=grade_subject,
                    assessment_type=assessment_type,
                    max_score=Decimal('100.00'),
                )
            assessments_by_key[key] = assessment
        assessments_by_id = {
            assessment.pk: assessment for assessment in assessments_by_key.values()
        }
        existing_marks = {
            (assessment_id, student_id): mark_id
            for mark_id, assessment_id, student_id in Mark.objects.filter(
                assessment_id__in=assessments_by_id,
                student_id__in=[student.pk for student in students],
            ).values_list('pk', 'assessment_id', 'student_id')
        }
        updated_marks = []
        new_marks = []
        update_time = timezone.now()
        for student, grade_subject, assessment_type, score in parsed_marks:
            assessment = assessments_by_key[(grade_subject.pk, assessment_type.pk)]
            mark_id = existing_marks.get((assessment.pk, student.pk))
            mark = Mark(
                id=mark_id,
                assessment=assessment,
                student=student,
                score=score,
                entered_by=username,
            )
            if mark_id:
                mark.entered_at = update_time
                updated_marks.append(mark)
            else:
                new_marks.append(mark)
        if updated_marks:
            Mark.objects.bulk_update(
                updated_marks,
                fields=('score', 'entered_by', 'entered_at'),
                batch_size=500,
            )
        if new_marks:
            Mark.objects.bulk_create(new_marks, batch_size=500)

    return {
        'message': f'Uploaded results for {len(seen_admissions)} students.',
        'students_count': len(seen_admissions),
        'marks_count': len(parsed_marks),
    }


def _rank_rows(rows, score_key, rank_key):
    ranked = sorted(
        rows,
        key=lambda row: (
            -row[score_key],
            row['student_name'].casefold(),
            row['admission_number'].casefold(),
        ),
    )
    previous_score = None
    current_rank = 0
    for index, row in enumerate(ranked, start=1):
        if row[score_key] != previous_score:
            current_rank = index
        row[rank_key] = current_rank
        previous_score = row[score_key]
    return ranked


def build_class_results(academic_term, grade):
    grade_subjects = list(
        GradeSubject.objects.filter(grade=grade)
        .select_related('subject')
        .order_by('subject__code')
    )
    students = list(
        Student.objects.filter(
            is_active=True,
            school_class__grade=str(grade.level),
        ).select_related('school_class').order_by('admission_number')
    )
    if not students:
        return {
            'grade': grade.name,
            'term_id': academic_term.pk,
            'subjects': [],
            'results': [],
            'subject_rankings': [],
        }

    student_ids = [student.pk for student in students]
    grade_subject_ids = [subject.pk for subject in grade_subjects]
    assessments_by_subject = defaultdict(list)
    assessments = list(
        Assessment.objects.filter(
            academic_term=academic_term,
            grade_subject_id__in=grade_subject_ids,
        ).select_related('assessment_type', 'grade_subject__subject')
        .order_by('grade_subject__subject__code', 'assessment_type__code')
    )
    for assessment in assessments:
        assessments_by_subject[assessment.grade_subject_id].append(assessment)

    mark_scores = {
        (mark['student_id'], mark['assessment_id']): mark['score']
        for mark in Mark.objects.filter(
            student_id__in=student_ids,
            assessment_id__in=[assessment.pk for assessment in assessments],
        ).values('student_id', 'assessment_id', 'score')
    }
    enrolled_pairs = set(
        StudentSubjectEnrolment.objects.filter(
            student_id__in=student_ids,
            grade_subject_id__in=grade_subject_ids,
        ).values_list('student_id', 'grade_subject_id')
    )
    grade_scales = list(GradeScale.objects.order_by('-min_score'))

    subject_rows = defaultdict(list)
    result_rows = []
    for student in students:
        student_name = ' '.join(
            name for name in (student.first_name, student.middle_name, student.last_name) if name
        )
        subject_scores = []
        for grade_subject in grade_subjects:
            if not grade_subject.is_core and (student.pk, grade_subject.pk) not in enrolled_pairs:
                continue
            subject_assessments = assessments_by_subject.get(grade_subject.pk, [])
            if not subject_assessments:
                continue
            student_marks = {
                assessment.pk: mark_scores.get((student.pk, assessment.pk))
                for assessment in subject_assessments
            }
            score, letter = compute_term_result_from_assessments(
                grade_subject,
                subject_assessments,
                student_marks,
                grade_scales,
            )
            if score is None:
                continue
            score = Decimal(score)
            row = {
                'student_id': student.pk,
                'student_name': student_name,
                'admission_number': student.admission_number,
                'stream': student.school_class.stream.strip(),
                'score': score,
                'grade': letter,
            }
            subject_rows[grade_subject.pk].append(row)
            subject_scores.append(score)

        total_marks = sum(subject_scores, Decimal('0.00'))
        average_score = (
            (total_marks / len(subject_scores)).quantize(Decimal('0.01'))
            if subject_scores else None
        )
        stream = student.school_class.stream.strip()
        result_rows.append({
            'student_id': student.pk,
            'student_name': student_name,
            'admission_number': student.admission_number,
            'stream': stream,
            'total_marks': total_marks,
            'average_score': average_score,
            'average_grade': compute_letter_grade(average_score, grade_scales),
        })

    subject_rankings = []
    for grade_subject in grade_subjects:
        rows = subject_rows.get(grade_subject.pk, [])
        if not rows:
            continue
        ranked_rows = _rank_rows(rows, 'score', 'rank')
        for row in ranked_rows:
            row['score'] = f"{row['score']:.2f}"
        subject_rankings.append({
            'subject_code': grade_subject.subject.code,
            'subject_name': grade_subject.subject.name,
            'rows': ranked_rows,
        })

    ranked_results = _rank_rows(result_rows, 'total_marks', 'overall_rank')
    stream_rank_rows = {}
    for stream_code in ('red', 'blue'):
        stream_rows = [
            row for row in result_rows
            if row['stream'].casefold() == stream_code
        ]
        for row in _rank_rows(stream_rows, 'total_marks', 'stream_rank'):
            stream_rank_rows[row['student_id']] = row['stream_rank']

    for row in ranked_results:
        row['stream_rank'] = stream_rank_rows.get(row['student_id'])
        row['total_marks'] = f"{row['total_marks']:.2f}"
        row['average_score'] = (
            f"{row['average_score']:.2f}" if row['average_score'] is not None else None
        )

    return {
        'grade': grade.name,
        'term_id': academic_term.pk,
        'subjects': [
            {
                'subject_code': item.subject.code,
                'subject_name': item.subject.name,
            }
            for item in grade_subjects
            if subject_rows.get(item.pk)
        ],
        'results': ranked_results,
        'subject_rankings': subject_rankings,
    }
