from rest_framework import serializers
from myapp.models import SchoolClass, Student
from .models import Assessment, Attendance, Mark, AcademicTerm, AssessmentType, GradeSubject


class AcademicTermSerializer(serializers.ModelSerializer):
    financial_year_name = serializers.CharField(source='financial_year.name', read_only=True)

    class Meta:
        model = AcademicTerm
        fields = ('id', 'financial_year', 'financial_year_name', 'term_number', 'opening_date', 'closing_date')


class GradeSubjectSerializer(serializers.ModelSerializer):
    grade_name = serializers.CharField(source='grade.name', read_only=True)
    subject_name = serializers.CharField(source='subject.name', read_only=True)
    subject_code = serializers.CharField(source='subject.code', read_only=True)
    allows_project = serializers.BooleanField(source='subject.allows_project', read_only=True)

    class Meta:
        model = GradeSubject
        fields = (
            'id', 'grade', 'grade_name', 'subject', 'subject_name',
            'subject_code', 'allows_project', 'is_core',
        )


class AssessmentTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = AssessmentType
        fields = ('id', 'code', 'name')

class MarkSerializer(serializers.ModelSerializer):
    student_name = serializers.SerializerMethodField()
    admission_number = serializers.CharField(source='student.admission_number', read_only=True)

    class Meta:
        model = Mark
        fields = ('id', 'assessment', 'student', 'student_name', 'admission_number', 'score')
        read_only_fields = ('id', 'student_name', 'admission_number')

    def get_student_name(self, obj):
        return ' '.join(
            name for name in (
                obj.student.first_name,
                obj.student.middle_name,
                obj.student.last_name,
            ) if name
        )

class AssessmentSerializer(serializers.ModelSerializer):
    subject_name = serializers.CharField(source='grade_subject.subject.name', read_only=True)
    assessment_type_name = serializers.CharField(source='assessment_type.name', read_only=True)
    marks = MarkSerializer(many=True, read_only=True)
    
    class Meta:
        model = Assessment
        fields = ('id', 'academic_term', 'grade_subject', 'assessment_type', 'assessment_type_name', 'subject_name', 'max_score', 'status', 'marks')
        read_only_fields = ('id', 'subject_name', 'assessment_type_name')


class AttendanceSerializer(serializers.ModelSerializer):
    student_name = serializers.SerializerMethodField()
    admission_number = serializers.CharField(source='student.admission_number', read_only=True)
    school_class_name = serializers.CharField(source='school_class.__str__', read_only=True)

    class Meta:
        model = Attendance
        fields = (
            'id', 'student', 'student_name', 'admission_number',
            'school_class', 'school_class_name', 'attendance_date',
            'status', 'remarks', 'recorded_by',
        )
        read_only_fields = fields

    def get_student_name(self, obj):
        return f'{obj.student.first_name} {obj.student.last_name}'.strip()


class AttendanceEntrySerializer(serializers.Serializer):
    student_id = serializers.PrimaryKeyRelatedField(
        source='student',
        queryset=Student.objects.filter(is_active=True),
    )
    status = serializers.ChoiceField(choices=Attendance.STATUS_CHOICES)
    remarks = serializers.CharField(required=False, allow_blank=True, max_length=250)


class AttendanceBulkRecordSerializer(serializers.Serializer):
    attendance_date = serializers.DateField()
    school_class_id = serializers.PrimaryKeyRelatedField(
        source='school_class',
        queryset=SchoolClass.objects.all(),
    )
    records = AttendanceEntrySerializer(many=True, allow_empty=False)

    def validate_records(self, records):
        student_ids = [record['student'].pk for record in records]
        if len(student_ids) != len(set(student_ids)):
            raise serializers.ValidationError('A student can only appear once per attendance date.')
        return records