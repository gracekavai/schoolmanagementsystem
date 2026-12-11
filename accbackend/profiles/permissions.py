# ============================================================
# Role-based permissions + student-scoping helpers.
# ============================================================

from rest_framework import permissions


ROLE_GROUPS = {
    'STUDENT': 'Students',
    'PARENT': 'Parents',
    'TEACHER': 'Teachers',
    'ACADEMIC_OFFICER': 'AcademicOfficers',
    'PRINCIPAL': 'Principals',
    'BURSAR': 'Bursars',
    'PROCUREMENT': 'Procurement',
    'STORE_KEEPER': 'StoreKeepers',
    'SCHOOL_ADMIN': 'SchoolAdmins',
}


def user_role(user):
    if not user or not user.is_authenticated:
        return None
    try:
        return user.profile.role
    except Exception:
        return None


def linked_student_ids(user):
    """Return the list of Student PKs the user is allowed to see."""
    if not user or not user.is_authenticated:
        return []
    try:
        profile = user.profile
    except Exception:
        return []
    if profile.student_id:
        return [profile.student_id]
    return []


def is_student_user(user):
    return user_role(user) in ('STUDENT', 'PARENT')


def is_finance_staff(user):
    return user_role(user) in ('BURSAR', 'SCHOOL_ADMIN', 'PRINCIPAL')


class HasRole(permissions.BasePermission):
    allowed_roles = ()

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        if request.user.is_superuser:
            return True
        return user_role(request.user) in self.allowed_roles


def role_in(*roles):
    return type(
        'HasRole_' + '_'.join(roles),
        (HasRole,),
        {'allowed_roles': roles},
    )


IsTeacher = role_in('TEACHER')
IsAcademicOfficer = role_in('ACADEMIC_OFFICER')
IsPrincipal = role_in('PRINCIPAL')
IsBursar = role_in('BURSAR')
IsProcurement = role_in('PROCUREMENT')
IsStoreKeeper = role_in('STORE_KEEPER')
IsStoresStaff = role_in('PROCUREMENT', 'STORE_KEEPER')
IsSchoolAdmin = role_in('SCHOOL_ADMIN', 'PRINCIPAL')
IsStaffAcademic = role_in('TEACHER', 'ACADEMIC_OFFICER', 'PRINCIPAL', 'SCHOOL_ADMIN')
IsStaffFinance = role_in('BURSAR', 'SCHOOL_ADMIN')
IsStaffInventory = role_in('PROCUREMENT', 'STORE_KEEPER', 'SCHOOL_ADMIN')


class IsStudentSelf(HasRole):
    allowed_roles = ('STUDENT', 'PARENT')

    def has_permission(self, request, view):
        if request.user and request.user.is_authenticated and request.user.is_superuser:
            return False
        return super().has_permission(request, view)