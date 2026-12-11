from decimal import Decimal
from django.db.models import Sum
from .models import Assessment, Mark, GradeScale, AssessmentType

def compute_letter_grade(score, grade_scales=None):
    """Returns the letter grade for a given numeric score based on the seed."""
    if score is None:
        return "-"
    scales = grade_scales
    if scales is None:
        scales = GradeScale.objects.order_by('-min_score')
    return next(
        (scale.letter for scale in scales if scale.min_score <= score),
        "E",
    )

def compute_term_result(student, academic_term, grade_subject):
    """
    Calculates the weighted score and letter grade for one student,
    in one subject, for one term.
    
    Rules:
    - If subject has no project: Midterm 50%, Endterm 50%
    - If subject has project: Midterm 40%, Endterm 40%, Project 20%
    - Missing marks default to 0 (handled by the Mark model).
    """
    
    # 1. Get all assessments for this subject/term
    assessments = Assessment.objects.filter(
        academic_term=academic_term,
        grade_subject=grade_subject
    ).select_related('assessment_type')

    if not assessments.exists():
        return None, None

    # 2. Fetch the student's marks
    marks = {
        m.assessment_id: m.score 
        for m in Mark.objects.filter(student=student, assessment__in=assessments)
    }
    return compute_term_result_from_assessments(
        grade_subject,
        list(assessments),
        marks,
    )


def compute_term_result_from_assessments(grade_subject, assessments, marks, grade_scales=None):
    """Calculate one subject result from preloaded assessments and marks."""
    if not assessments:
        return None, None

    # 3. Determine weights based on subject rules
    has_project = grade_subject.subject.allows_project
    
    # Define the weights we expect to find
    if has_project:
        weights = {
            'MID': Decimal('0.40'),
            'END': Decimal('0.40'),
            'PROJ': Decimal('0.20'),
        }
    else:
        weights = {
            'MID': Decimal('0.50'),
            'END': Decimal('0.50'),
            'PROJ': Decimal('0.00'), # Ignore project if not allowed
        }

    total_weighted_score = Decimal('0.00')

    # 4. Calculate
    for assessment in assessments:
        code = assessment.assessment_type.code
        weight = weights.get(code, Decimal('0.00'))
        
        if weight == 0:
            continue

        # Fetch mark. If it doesn't exist or is None, it is 0.
        raw_score = marks.get(assessment.id)
        if raw_score is None:
            raw_score = Decimal('0.00')
            
        percentage = (raw_score / assessment.max_score) * 100
        total_weighted_score += (percentage * weight)

    # Round to 2 decimal places
    final_score = round(total_weighted_score, 2)
    
    # 5. Get Letter Grade
    letter = compute_letter_grade(final_score, grade_scales)

    return final_score, letter