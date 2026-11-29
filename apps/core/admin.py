from django.contrib import admin

from .models import AISummary, Announcement, PublicInternStory, Semester


@admin.register(Semester)
class SemesterAdmin(admin.ModelAdmin):
    list_display = ('name', 'start_date', 'end_date', 'late_rule', 'is_current')
    list_filter = ('is_current',)


@admin.register(Announcement)
class AnnouncementAdmin(admin.ModelAdmin):
    list_display = ('title', 'audience', 'is_published', 'published_by', 'published_at')
    list_filter = ('audience', 'is_published')
    search_fields = ('title', 'body')


@admin.register(PublicInternStory)
class PublicInternStoryAdmin(admin.ModelAdmin):
    list_display = ('title', 'student', 'company', 'is_visible', 'published_at')
    list_filter = ('is_visible',)
    search_fields = ('title', 'experience_text')


@admin.register(AISummary)
class AISummaryAdmin(admin.ModelAdmin):
    list_display = ('__str__', 'model_name', 'requested_by', 'generated_at')
    list_filter = ('content_type',)
