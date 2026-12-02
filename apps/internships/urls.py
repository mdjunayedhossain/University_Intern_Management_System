from django.urls import path

from . import views

app_name = 'internships'

urlpatterns = [
    path('', views.search, name='search'),
    path('recommended/', views.recommended, name='recommended'),
    path('<int:pk>/', views.internship_detail, name='internship_detail'),
    path('<int:pk>/apply/', views.apply, name='apply'),
    path('applications/', views.my_applications, name='my_applications'),
    path('applications/<int:pk>/withdraw/', views.withdraw, name='withdraw'),
    path('posts/', views.company_posts, name='company_posts'),
    path('posts/new/', views.post_form, name='post_create'),
    path('posts/<int:pk>/edit/', views.post_form, name='post_edit'),
    path('posts/<int:pk>/status/<str:status>/', views.post_status, name='post_status'),
    path('api/draft-post/', views.api_draft_post, name='api_draft_post'),
    path('applicants/', views.company_applicants, name='company_applicants'),
    path('applicants/<int:pk>/', views.application_detail, name='application_detail'),
    path('applicants/<int:pk>/<str:action>/', views.application_action, name='application_action'),
    path('interns/', views.company_interns, name='company_interns'),
    path('history/', views.history, name='history'),
    path('placements/', views.placement_list, name='placement_list'),
    path('placements/<int:pk>/status/', views.placement_status, name='placement_status'),
]
