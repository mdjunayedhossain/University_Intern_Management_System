from django.contrib import admin

from .models import Application, Internship, Placement


@admin.register(Internship)
class InternshipAdmin(admin.ModelAdmin):
    list_display = ('title', 'company', 'field', 'location', 'duration_weeks', 'slots', 'status')
    list_filter = ('status', 'field', 'semester')
    search_fields = ('title', 'company__name', 'requirements')


@admin.register(Application)
class ApplicationAdmin(admin.ModelAdmin):
    list_display = ('student', 'internship', 'status', 'match_score', 'applied_at')
    list_filter = ('status',)
    search_fields = ('student__student_id', 'internship__title')


@admin.register(Placement)
class PlacementAdmin(admin.ModelAdmin):
    list_display = ('student', 'internship', 'start_date', 'end_date', 'status')
    list_filter = ('status',)
