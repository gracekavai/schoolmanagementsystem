from django.contrib import admin

from .models import Attendance, Assessment, AssessmentType, AcademicTerm, Grade, GradeScale, GradeSubject, Mark, StudentSubjectEnrolment, Subject


@admin.register(Attendance)
class AttendanceAdmin(admin.ModelAdmin):
    list_display = ('attendance_date', 'student', 'school_class', 'status', 'recorded_by')
    list_filter = ('attendance_date', 'school_class', 'status')
    search_fields = ('student__admission_number', 'student__first_name', 'student__last_name')


admin.site.register((Assessment, AssessmentType, AcademicTerm, Grade, GradeScale, GradeSubject, Mark, StudentSubjectEnrolment, Subject))
