from django.urls import path
from . import views

urlpatterns = [
    path('', views.newsletter_list, name='newsletter_list'),
    path('subscribe/', views.newsletter_subscribe, name='newsletter_subscribe'),
    path('create/', views.newsletter_create, name='newsletter_create'),
    path('<int:pk>/', views.newsletter_detail, name='newsletter_detail'),
    path('<int:pk>/update/', views.newsletter_update, name='newsletter_update'),
    path('<int:pk>/delete/', views.newsletter_delete, name='newsletter_delete'),
]
