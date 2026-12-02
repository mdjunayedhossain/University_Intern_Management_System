"""Root URL configuration for UIMS. Uploaded media is never served publicly (D-008)."""

from django.contrib import admin
from django.templatetags.static import static
from django.urls import include, path
from django.views.generic import RedirectView

admin.site.site_header = 'UIMS maintenance (developers only)'

urlpatterns = [
    path('favicon.ico', RedirectView.as_view(url=static('img/favicon.svg'), permanent=True)),
    path('django-admin/', admin.site.urls),  # D-005: developer tool, not the University Admin UI
    path('accounts/', include('apps.accounts.urls')),
    path('profiles/', include('apps.profiles.urls')),
    path('internships/', include('apps.internships.urls')),
    path('proposals/', include('apps.proposals.urls')),
    path('tasks/', include('apps.tasks.urls')),
    path('meetings/', include('apps.meetings.urls')),
    path('extensions/', include('apps.extensions.urls')),
    path('evaluations/', include('apps.evaluations.urls')),
    path('notifications/', include('apps.notifications.urls')),
    path('reports/', include('apps.reports.urls')),
    path('', include('apps.core.urls')),
]
