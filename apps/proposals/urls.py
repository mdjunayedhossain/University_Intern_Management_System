from django.urls import path

from . import views

app_name = 'proposals'

urlpatterns = [
    path('', views.my_proposals, name='my_proposals'),
    path('new/', views.proposal_create, name='proposal_create'),
    path('<int:previous_pk>/revise/', views.proposal_create, name='proposal_revise'),
    path('<int:pk>/', views.proposal_detail, name='proposal_detail'),
    path('<int:pk>/review/', views.review, name='review'),
    path('queue/', views.queue, name='queue'),
]
