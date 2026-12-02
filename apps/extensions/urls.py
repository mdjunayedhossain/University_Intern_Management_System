from django.urls import path

from . import views

app_name = 'extensions'

urlpatterns = [
    path('', views.my_extensions, name='my_extensions'),
    path('new/', views.extension_create, name='extension_create'),
    path('<int:pk>/', views.extension_detail, name='extension_detail'),
    path('<int:pk>/opinion/', views.give_opinion, name='give_opinion'),
    path('<int:pk>/decide/', views.decide, name='decide'),
    path('review/', views.supervisor_list, name='supervisor_list'),
    path('sign-off/', views.admin_list, name='admin_list'),
]
