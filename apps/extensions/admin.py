from django.contrib import admin

from .models import ExtensionDecision, ExtensionOpinion, ExtensionRequest


class ExtensionOpinionInline(admin.TabularInline):
    model = ExtensionOpinion
    extra = 0


class ExtensionDecisionInline(admin.StackedInline):
    model = ExtensionDecision
    extra = 0


@admin.register(ExtensionRequest)
class ExtensionRequestAdmin(admin.ModelAdmin):
    list_display = ('placement', 'current_end_date', 'new_end_date', 'status', 'requested_at')
    list_filter = ('status',)
    inlines = [ExtensionOpinionInline, ExtensionDecisionInline]


@admin.register(ExtensionOpinion)
class ExtensionOpinionAdmin(admin.ModelAdmin):
    list_display = ('request', 'given_by', 'given_by_role', 'opinion', 'given_at')
    list_filter = ('given_by_role', 'opinion')


@admin.register(ExtensionDecision)
class ExtensionDecisionAdmin(admin.ModelAdmin):
    list_display = ('request', 'decided_by', 'decision', 'decided_at')
    list_filter = ('decision',)
