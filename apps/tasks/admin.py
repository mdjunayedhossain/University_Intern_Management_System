from django.contrib import admin

from .models import Task, TaskReview, TaskSubmission


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ('title', 'placement', 'assigned_by', 'deadline', 'assigned_at')
    search_fields = ('title',)


class TaskReviewInline(admin.TabularInline):
    model = TaskReview
    extra = 0


@admin.register(TaskSubmission)
class TaskSubmissionAdmin(admin.ModelAdmin):
    list_display = ('__str__', 'placement', 'task', 'submitted_at', 'is_late')
    list_filter = ('is_late',)
    readonly_fields = ('is_late',)
    inlines = [TaskReviewInline]


@admin.register(TaskReview)
class TaskReviewAdmin(admin.ModelAdmin):
    list_display = ('submission', 'reviewer', 'reviewer_kind', 'rating', 'reviewed_at')
    list_filter = ('reviewer_kind', 'rating')
