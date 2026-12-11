from decimal import Decimal
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models
from django.utils import timezone
from myapp.models import SchoolClass, Student, FinancialYear

# ============================================================
# 1. SUBJECTS & GRADES
# ============================================================

class Grade(models.Model):
    name = models.CharField(max_length=20, unique=True)  # e.g., "Grade 10"
    level = models.PositiveSmallIntegerField(help_text="Numeric level for ordering (10, 11, 12)")

    class Meta:
        ordering = ['level']

    def __str__(self):
        return self.name


class Subject(models.Model):
    code = models.CharField(max_length=10, unique=True)  # e.g., "MATH"
    name = models.CharField(max_length=100)              # e.g., "Mathematics"
    allows_project = models.BooleanField(
        default=False,
        help_text="If True, this subject uses the 40/40/20 weighting (Midterm/Endterm/Project)."
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['code']

    def __str__(self):
        return f'{self.code} — {self.name}'


class GradeSubject(models.Model):
    grade = models.ForeignKey(Grade, on_delete=models.CASCADE, related_name='subjects')
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT, related_name='grade_offerings')
    is_core = models.BooleanField(
        default=True,
        help_text="True = all students take it. False = students must enrol explicitly."
    )

    class Meta:
        unique_together = ('grade', 'subject')
        ordering = ['grade__level', 'subject__code']

    def __str__(self):
        kind = 'Core' if self.is_core else 'Elective'
        return f'{self.grade} — {self.subject.code} ({kind})'

# ============================================================
# 2. TERMS & ASSESSMENTS
# ============================================================

class AcademicTerm(models.Model):
    TERM_CHOICES = [(1, 'Term 1'), (2, 'Term 2'), (3, 'Term 3')]
    financial_year = models.ForeignKey(FinancialYear, on_delete=models.PROTECT, related_name='academic_terms')
    term_number = models.PositiveSmallIntegerField(choices=TERM_CHOICES)
    opening_date = models.DateField()
    closing_date = models.DateField()

    class Meta:
        unique_together = ('financial_year', 'term_number')
        ordering = ['financial_year__start_date', 'term_number']

    def clean(self):
        if self.closing_date <= self.opening_date:
            raise ValidationError('Closing date must be after opening date.')

    def __str__(self):
        return f'{self.financial_year.name} — Term {self.term_number}'


class AssessmentType(models.Model):
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=50)

    class Meta:
        ordering = ['code']

    def __str__(self):
        return self.code


class Assessment(models.Model):
    STATUS = [
        ('DRAFT', 'Draft'),
        ('APPROVED', 'Approved by Officer'),
        ('PUBLISHED', 'Published by Principal'),
    ]
    
    academic_term = models.ForeignKey(AcademicTerm, on_delete=models.PROTECT, related_name='assessments')
    grade_subject = models.ForeignKey(GradeSubject, on_delete=models.PROTECT, related_name='assessments')
    assessment_type = models.ForeignKey(AssessmentType, on_delete=models.PROTECT)
    max_score = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal('100.00'))
    
    # New fields:
    status = models.CharField(max_length=15, choices=STATUS, default='DRAFT')
    approved_by = models.CharField(max_length=150, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ('academic_term', 'grade_subject', 'assessment_type')
        ordering = ['-academic_term__term_number', 'grade_subject__subject__code']

    def __str__(self):
        return f'{self.grade_subject} — {self.assessment_type.code} — {self.academic_term}'
# ============================================================
# 3. MARKS & ENROLMENT
# ============================================================

class StudentSubjectEnrolment(models.Model):
    """Only electives need a row here. Core subjects are implicit."""
    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name='subject_enrolments')
    grade_subject = models.ForeignKey(GradeSubject, on_delete=models.PROTECT, related_name='student_enrolments')

    class Meta:
        unique_together = ('student', 'grade_subject')

    def clean(self):
        if self.grade_subject.is_core:
            raise ValidationError('Core subjects are automatic. Do not create an enrolment row.')


class Mark(models.Model):
    assessment = models.ForeignKey(Assessment, on_delete=models.PROTECT, related_name='marks')
    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name='marks')
    score = models.DecimalField(
        max_digits=6, decimal_places=2, null=True, blank=True,
        help_text="Leave blank if student was absent (counts as 0)."
    )
    entered_by = models.CharField(max_length=150, blank=True)
    entered_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('assessment', 'student')
        ordering = ['assessment', 'student__admission_number']

    def clean(self):
        if self.score is not None:
            if self.score < Decimal('0.00') or self.score > self.assessment.max_score:
                raise ValidationError(f'Score must be between 0 and {self.assessment.max_score}.')

    def save(self, *args, **kwargs):
        # If score is null, force it to 0 as per your rule "missed assessment is 0"
        if self.score is None:
            self.score = Decimal('0.00')
        super().save(*args, **kwargs)


class Attendance(models.Model):
    STATUS_CHOICES = [
        ('PRESENT', 'Present'),
        ('ABSENT', 'Absent'),
        ('LATE', 'Late'),
        ('EXCUSED', 'Excused'),
    ]

    student = models.ForeignKey(
        Student, on_delete=models.PROTECT, related_name='attendance_records',
    )
    school_class = models.ForeignKey(
        SchoolClass, on_delete=models.PROTECT, related_name='attendance_records',
    )
    attendance_date = models.DateField(default=timezone.localdate)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES)
    remarks = models.CharField(max_length=250, blank=True)
    recorded_by = models.CharField(max_length=150, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-attendance_date', 'student__admission_number']
        constraints = [
            models.UniqueConstraint(
                fields=['student', 'attendance_date'],
                name='unique_student_attendance_per_day',
            ),
        ]

    def __str__(self):
        return f'{self.student.admission_number} — {self.attendance_date} — {self.status}'


# ============================================================
# 4. GRADE SCALE
# ============================================================

class GradeScale(models.Model):
    letter = models.CharField(max_length=4)  # "A", "A-", "B+"
    min_score = models.DecimalField(max_digits=6, decimal_places=2)
    max_score = models.DecimalField(max_digits=6, decimal_places=2)
    points = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['-min_score']
        constraints = [models.UniqueConstraint(fields=['letter'], name='unique_letter_grade')]

    def __str__(self):
        return f'{self.letter} ({self.min_score}–{self.max_score})'