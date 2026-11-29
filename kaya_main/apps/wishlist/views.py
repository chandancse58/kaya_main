from django.contrib import messages
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from home.utils import ensure_session_key, get_active_products_qs, get_current_customer
from products.models import Product
from .models import WishlistItem


def _get_wishlist_queryset(request):
    customer = get_current_customer(request)
    session_key = ensure_session_key(request)
    active_filter = (
        Q(product__status__in=["published", "out_of_stock"])
        & Q(product__is_active=True)
        & Q(product__category__is_active=True)
        & (Q(product__subcategory__isnull=True) | Q(product__subcategory__is_active=True))
    )
    if customer:
        # Merge any guest wishlist items seamlessly
        WishlistItem.objects.filter(
            session_key=session_key, customer__isnull=True
        ).exclude(
            product_id__in=WishlistItem.objects.filter(customer=customer).values_list("product_id", flat=True)
        ).update(customer=customer)
        return (
            WishlistItem.objects.filter(customer=customer)
            .filter(active_filter)
            .select_related("product", "product__category")
        )
    return (
        WishlistItem.objects.filter(session_key=session_key, customer__isnull=True)
        .filter(active_filter)
        .select_related("product", "product__category")
    )


def wishlist_view(request):
    items = _get_wishlist_queryset(request)
    return render(request, "wishlist/wishlist.html", {"wishlist_items": items})


@require_POST
def toggle_wishlist(request, slug):
    product = get_object_or_404(get_active_products_qs(), slug=slug)
    customer = get_current_customer(request)
    session_key = ensure_session_key(request)

    if customer:
        item = WishlistItem.objects.filter(customer=customer, product=product).first()
    else:
        item = WishlistItem.objects.filter(
            session_key=session_key, customer__isnull=True, product=product
        ).first()

    if item:
        item.delete()
        added = False
        msg = f"Removed '{product.name}' from your wishlist."
    else:
        WishlistItem.objects.create(
            customer=customer,
            session_key=None if customer else session_key,
            product=product,
        )
        added = True
        msg = f"Added '{product.name}' to your wishlist."

    count = _get_wishlist_queryset(request).count()

    if request.headers.get("X-Requested-With") == "XMLHttpRequest" or request.accepts("application/json"):
        return JsonResponse({
            "success": True,
            "added": added,
            "count": count,
            "message": msg,
        })

    messages.success(request, msg)
    return redirect(request.META.get("HTTP_REFERER") or "wishlist_view")
