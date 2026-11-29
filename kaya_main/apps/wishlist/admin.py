from django.contrib import admin
from .models import WishlistItem


@admin.register(WishlistItem)
class WishlistItemAdmin(admin.ModelAdmin):
    list_display = ("id", "customer", "session_key", "product", "created_at")
    search_fields = ("customer__username", "customer__mobile", "product__name")
    list_filter = ("created_at",)
