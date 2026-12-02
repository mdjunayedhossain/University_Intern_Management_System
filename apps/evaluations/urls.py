from django.urls import path

from . import views

app_name = 'evaluations'

urlpatterns = [
    path('', views.grading_list, name='grading_list'),
    path('placements/<int:placement_pk>/grade/', views.grade_student, name='grade_student'),
    path('placements/<int:placement_pk>/complete/', views.complete, name='complete'),
    path('placements/<int:placement_pk>/company/', views.company_evaluation, name='company_evaluation'),
    path('placements/<int:placement_pk>/certificate/', views.certificate_issue, name='certificate_issue'),
    path('my-result/', views.student_result, name='student_result'),
    path('semesters/<int:semester_pk>/weights/', views.grading_weights, name='grading_weights'),
]
