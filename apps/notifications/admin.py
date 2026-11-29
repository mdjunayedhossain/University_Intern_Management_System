from django.contrib import admin

from .models import Notification


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ('title', 'recipient', 'event_type', 'is_read', 'emailed_at', 'created_at')
    list_filter = ('event_type', 'is_read')
    search_fields = ('title', 'message', 'recipient__email')
