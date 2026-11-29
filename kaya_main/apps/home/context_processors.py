from django.db.models import Q
from decimal import Decimal
from products.models import ProductCategory
from site_settings.models import WebsiteSetting, InformationPage
from wishlist.models import WishlistItem
from .utils import get_active_cart_order, get_current_customer, ensure_session_key


def storefront_context(request):
    """
    Provide global storefront navigation, site settings, cart summary, and
    wishlist data across all templates.
    """
    # Skip heavy storefront queries on Django admin or dashboard paths
    path = request.path or ""
    if path.startswith("/admin/") or path.startswith("/kyadmin/"):
        return {}

    categories = ProductCategory.objects.filter(is_active=True).order_by("name")
    site_setting = WebsiteSetting.objects.first()
    footer_pages = InformationPage.objects.filter(is_active=True).order_by("sort_order", "title")

    customer = get_current_customer(request)
    session_key = ensure_session_key(request)

    order = get_active_cart_order(request, prefetch=True)
    cart_items = []
    cart_item_count = 0
    total_quantity = 0
    subtotal = Decimal("0.00")
    tax_amount = Decimal("0.00")
    shipping_fee = Decimal("0.00")
    discount_amount = Decimal("0.00")
    total_amount = Decimal("0.00")

    if order:
        cart_items = getattr(order, "prefetched_items", list(order.items.all()))
        cart_item_count = len(cart_items)
        total_quantity = sum((item.quantity or 0) for item in cart_items)
        subtotal = sum(
            (item.total_price or Decimal("0.00") for item in cart_items),
            Decimal("0.00"),
        )
        tax_amount = order.tax_amount or Decimal("0.00")
        shipping_fee = order.shipping_fee or Decimal("0.00")
        discount_amount = order.discount_amount or Decimal("0.00")
        total_amount = max(
            subtotal + tax_amount + shipping_fee - discount_amount,
            Decimal("0.00"),
        )

    if customer:
        wishlist_qs = WishlistItem.objects.filter(customer=customer)
    else:
        wishlist_qs = WishlistItem.objects.filter(
            session_key=session_key, customer__isnull=True
        )
    wishlist_qs = wishlist_qs.filter(
        product__status__in=["published", "out_of_stock"],
        product__is_active=True,
        product__category__is_active=True,
    ).filter(Q(product__subcategory__isnull=True) | Q(product__subcategory__is_active=True))

    wishlist_product_ids = list(wishlist_qs.values_list("product_id", flat=True))

    return {
        "categories": categories,
        "site_setting": site_setting,
        "footer_pages": footer_pages,
        "active_customer": customer,
        "active_cart_order": order,
        "cart_items": cart_items,
        "cart_item_count": cart_item_count,
        "total_quantity": total_quantity,
        "subtotal": subtotal,
        "tax_amount": tax_amount,
        "shipping_fee": shipping_fee,
        "discount_amount": discount_amount,
        "total_amount": total_amount,
        "wishlist_product_ids": wishlist_product_ids,
        "wishlist_count": len(wishlist_product_ids),
    }
