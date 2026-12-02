from django.urls import path

from . import views

app_name = 'accounts'

urlpatterns = [
    path('register/', views.register_choice, name='register'),
    path('register/<slug:role>/', views.register, name='register_role'),
    path('pending/', views.registration_pending, name='pending'),
    path('login/', views.UIMSLoginView.as_view(), name='login'),
    path('logout/', views.UIMSLogoutView.as_view(), name='logout'),
    path('password/forgot/', views.forgot_password, name='forgot_password'),
    path('password/reset/', views.reset_password, name='reset_password'),
    path('users/', views.user_list, name='user_list'),
    path('users/<int:pk>/', views.user_detail, name='user_detail'),
    path('users/<int:pk>/role/', views.user_change_role, name='user_change_role'),
    path('users/<int:pk>/<str:action>/', views.user_action, name='user_action'),
    path('departments/', views.department_list, name='department_list'),
    path('departments/<int:pk>/', views.department_edit, name='department_edit'),
]
