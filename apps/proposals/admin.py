from django.contrib import admin

from .models import ProjectProposal, ProposalReview


class ProposalReviewInline(admin.TabularInline):
    model = ProposalReview
    extra = 0


@admin.register(ProjectProposal)
class ProjectProposalAdmin(admin.ModelAdmin):
    list_display = ('title', 'student', 'version', 'status', 'submitted_at')
    list_filter = ('status',)
    search_fields = ('title', 'student__student_id')
    inlines = [ProposalReviewInline]


@admin.register(ProposalReview)
class ProposalReviewAdmin(admin.ModelAdmin):
    list_display = ('proposal', 'reviewer', 'decision', 'reviewed_at')
    list_filter = ('decision',)
