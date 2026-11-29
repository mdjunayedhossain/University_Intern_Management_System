from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import Department, User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ('username', 'email', 'first_name', 'last_name', 'role', 'approval_status', 'is_active')
    list_filter = ('role', 'approval_status', 'is_active', 'is_staff')
    search_fields = ('username', 'email', 'first_name', 'last_name')
    fieldsets = BaseUserAdmin.fieldsets + (
        ('UIMS', {'fields': ('phone', 'role', 'approval_status', 'approved_by', 'approved_at')}),
    )
    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        ('UIMS', {'fields': ('email', 'first_name', 'last_name', 'role', 'approval_status')}),
    )


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ('name', 'code', 'is_active')
    search_fields = ('name', 'code')
