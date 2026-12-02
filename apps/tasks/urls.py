from django.urls import path

from . import views

app_name = 'tasks'

urlpatterns = [
    path('', views.student_tasks, name='student_tasks'),
    path('submit/', views.submission_create, name='submission_create'),
    path('supervise/', views.supervisor_tasks, name='supervisor_tasks'),
    path('supervise/new/', views.task_create, name='task_create'),
    path('reviews/', views.review_queue, name='review_queue'),
    path('submissions/<int:pk>/', views.submission_detail, name='submission_detail'),
    path('submissions/<int:pk>/review/', views.submission_review, name='submission_review'),
    path('submissions/<int:pk>/api/draft-comment/', views.api_draft_comment, name='api_draft_comment'),
    path('placements/<int:placement_pk>/summary/', views.placement_summary, name='placement_summary'),
]
