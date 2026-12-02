from django.urls import path

from . import views

app_name = 'profiles'

urlpatterns = [
    path('me/', views.my_profile, name='my_profile'),
    path('me/password/', views.change_password, name='change_password'),
    path('company/', views.company_profile, name='company_profile'),
    path('students/<int:pk>/', views.student_detail, name='student_detail'),
    path('my-students/', views.my_students, name='my_students'),
    path('company-requests/', views.company_requests, name='company_requests'),
    path('company-requests/<int:pk>/<str:decision>/', views.company_review, name='company_review'),
    path('assignments/', views.assignments, name='assignments'),
    path('assignments/student/<int:student_pk>/', views.assignment_edit, name='assignment_edit'),
    path('assignments/<int:pk>/end/', views.assignment_end, name='assignment_end'),
    path('supervisors/', views.supervisor_limits, name='supervisor_limits'),
    path('supervisors/<int:pk>/limit/', views.supervisor_limit_update, name='supervisor_limit_update'),
]
