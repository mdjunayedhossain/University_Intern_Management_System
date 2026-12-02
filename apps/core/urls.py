from django.urls import path

from . import files, settings_views, views

app_name = 'core'

urlpatterns = [
    path('', views.home, name='home'),
    path('dashboard/', views.dashboard, name='dashboard'),
    path('public/', views.public_page, name='public_page'),
    path('about/', views.about, name='about'),
    path('faq/', views.faq, name='faq'),
    path('contact/', views.contact, name='contact'),
    path('privacy/', views.privacy, name='privacy'),
    path('terms/', views.terms, name='terms'),
    path('credits/', views.credits, name='credits'),
    path('stories/', views.my_stories, name='my_stories'),
    path('stories/new/', views.story_form, name='story_create'),
    path('stories/<int:pk>/edit/', views.story_form, name='story_edit'),
    path('stories/moderate/', views.story_moderation, name='story_moderation'),
    path('stories/<int:pk>/visibility/', views.story_hide, name='story_hide'),
    path('semesters/', views.semester_list, name='semester_list'),
    path('semesters/new/', views.semester_form, name='semester_create'),
    path('semesters/<int:pk>/edit/', views.semester_form, name='semester_edit'),
    path('semesters/<int:pk>/current/', views.semester_make_current, name='semester_make_current'),
    path('announcements/', views.announcement_list, name='announcement_list'),
    path('announcements/new/', views.announcement_form, name='announcement_create'),
    path('announcements/<int:pk>/edit/', views.announcement_form, name='announcement_edit'),
    path('settings/', settings_views.site_settings_view, name='site_settings'),
    path('files/<slug:kind>/<int:pk>/', files.file_download, name='file_download'),
]
