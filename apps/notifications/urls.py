from django.urls import path

from . import views

app_name = 'notifications'

urlpatterns = [
    path('', views.notification_list, name='list'),
    path('<int:pk>/open/', views.notification_open, name='open'),
    path('<int:pk>/read/', views.notification_mark_read, name='mark_read'),
    path('read-all/', views.notification_mark_all, name='mark_all'),
    path('api/unread/', views.api_unread_count, name='api_unread'),
]
