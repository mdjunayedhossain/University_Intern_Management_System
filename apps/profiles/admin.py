from django.contrib import admin

from .models import (
    Company,
    CompanySupervisorProfile,
    StudentProfile,
    SupervisorAssignment,
    UniversitySupervisorProfile,
)


@admin.register(StudentProfile)
class StudentProfileAdmin(admin.ModelAdmin):
    list_display = ('student_id', 'user', 'department', 'batch', 'cgpa', 'status')
    list_filter = ('department', 'status', 'batch')
    search_fields = ('student_id', 'user__first_name', 'user__last_name', 'user__email', 'skills')


@admin.register(UniversitySupervisorProfile)
class UniversitySupervisorProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'department', 'designation', 'max_students', 'active_student_count')
    list_filter = ('department',)
    search_fields = ('user__first_name', 'user__last_name', 'user__email')


@admin.register(Company)
class CompanyAdmin(admin.ModelAdmin):
    list_display = ('name', 'industry', 'access_status', 'access_requested_at', 'reviewed_by')
    list_filter = ('access_status', 'industry')
    search_fields = ('name',)


@admin.register(CompanySupervisorProfile)
class CompanySupervisorProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'company', 'designation')
    list_filter = ('company',)
    search_fields = ('user__first_name', 'user__last_name', 'user__email', 'company__name')


@admin.register(SupervisorAssignment)
class SupervisorAssignmentAdmin(admin.ModelAdmin):
    list_display = ('student', 'university_supervisor', 'company_supervisor', 'is_active', 'assigned_at')
    list_filter = ('is_active',)
