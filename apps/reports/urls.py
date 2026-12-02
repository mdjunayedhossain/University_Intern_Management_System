from django.urls import path

from . import views

app_name = 'reports'

urlpatterns = [
    path('', views.analytics, name='analytics'),
    path('exports/', views.exports, name='exports'),
    path('api/summary/', views.api_report_summary, name='api_summary'),
    path('audit/', views.audit_trail, name='audit_trail'),
    path('backups/', views.backups, name='backups'),
    path('backups/run/', views.backup_run, name='backup_run'),
]
