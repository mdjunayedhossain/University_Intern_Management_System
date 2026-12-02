from django.urls import path

from . import views

app_name = 'meetings'

urlpatterns = [
    path('', views.meeting_list, name='meeting_list'),
    path('request/', views.request_create, name='request_create'),
    path('requests/<int:pk>/cancel/', views.request_cancel, name='request_cancel'),
    path('requests/<int:pk>/decline/', views.request_decline, name='request_decline'),
    path('schedule/', views.schedule, name='schedule'),
    path('<int:pk>/', views.meeting_detail, name='meeting_detail'),
    path('<int:pk>/<str:action>/', views.meeting_action, name='meeting_action'),
    path('calendar/', views.calendar, name='calendar'),
    path('api/events/', views.api_events, name='api_events'),
]
