from django.contrib import admin

from .models import CalendarEvent, Meeting, MeetingRequest


@admin.register(MeetingRequest)
class MeetingRequestAdmin(admin.ModelAdmin):
    list_display = ('student', 'supervisor', 'preferred_time', 'status', 'requested_at')
    list_filter = ('status',)


@admin.register(Meeting)
class MeetingAdmin(admin.ModelAdmin):
    list_display = ('title', 'organizer', 'student', 'platform', 'scheduled_at', 'status')
    list_filter = ('platform', 'status')


@admin.register(CalendarEvent)
class CalendarEventAdmin(admin.ModelAdmin):
    list_display = ('title', 'owner', 'event_type', 'start_at', 'end_at')
    list_filter = ('event_type',)
