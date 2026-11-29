from django.contrib import admin

from .models import AuditEvent, BackupJob, Report


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ('report_type', 'file_format', 'generated_by', 'generated_at')
    list_filter = ('report_type', 'file_format')


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    """Read-only: audit events cannot be added, changed or deleted from the admin (NF7)."""

    list_display = ('created_at', 'actor', 'action', 'object_type', 'object_id', 'ip_address')
    list_filter = ('action', 'object_type')
    search_fields = ('action', 'object_type', 'object_id', 'actor__username')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(BackupJob)
class BackupJobAdmin(admin.ModelAdmin):
    list_display = ('started_at', 'status', 'triggered_by', 'completed_at')
    list_filter = ('status',)
