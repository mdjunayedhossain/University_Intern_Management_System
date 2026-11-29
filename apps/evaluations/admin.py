from django.contrib import admin

from .models import Certificate, Evaluation, FinalGrade, FinalReport, GradingComponent


@admin.register(GradingComponent)
class GradingComponentAdmin(admin.ModelAdmin):
    list_display = ('semester', 'component', 'weight')
    list_filter = ('semester',)


@admin.register(FinalReport)
class FinalReportAdmin(admin.ModelAdmin):
    list_display = ('placement', 'submitted_at')


@admin.register(Evaluation)
class EvaluationAdmin(admin.ModelAdmin):
    list_display = ('placement', 'component', 'evaluator', 'marks', 'submitted_at')
    list_filter = ('component__component',)


@admin.register(FinalGrade)
class FinalGradeAdmin(admin.ModelAdmin):
    list_display = ('placement', 'total_percentage', 'grade_level', 'computed_at')
    list_filter = ('grade_level',)
    readonly_fields = ('grade_level',)


@admin.register(Certificate)
class CertificateAdmin(admin.ModelAdmin):
    list_display = ('certificate_no', 'placement', 'issued_by', 'issued_at')
    search_fields = ('certificate_no',)
