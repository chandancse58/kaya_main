from django.urls import path
from . import views

urlpatterns = [
    path("", views.wishlist_view, name="wishlist_view"),
    path("toggle/<slug:slug>/", views.toggle_wishlist, name="toggle_wishlist"),
]
