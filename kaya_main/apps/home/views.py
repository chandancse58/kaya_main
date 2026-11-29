import uuid
from decimal import Decimal
from functools import wraps
from urllib.parse import quote_plus

from django.contrib import messages
from django.core.paginator import EmptyPage, PageNotAnInteger, Paginator
from django.db import transaction
from django.db.models import Avg, Count, Prefetch, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import Address
from contact.models import ContactMessage
from newsletters.models import Newsletter
from orders.models import Order, OrderItem
from products.models import CustomerAddresses, Product, ProductCategory, ProductImage, ProductVariant, Review
from site_settings.models import Banner, InformationPage, WebsiteSetting
from .utils import (
    ensure_session_key,
    get_active_cart_order,
    get_active_products_qs,
    get_current_customer,
    get_customer_saved_addresses,
    prune_inactive_cart_items,
    recalculate_order_totals,
)


def clear_customer_session(request):
    """Remove customer session keys without clearing the guest cart session."""
    for key in (
        "customer_id",
        "customer_username",
        "customer_mobile",
        "customer_email",
        "customer_first_name",
        "customer_session_key",
    ):
        request.session.pop(key, None)
    request.session.modified = True


def customer_login_required(view_func):
    """Require an authenticated non-superuser Customer (session or Django auth)."""

    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        ensure_session_key(request)
        customer = get_current_customer(request)
        if not customer:
            clear_customer_session(request)
            request.session["checkout_next_url"] = request.get_full_path()
            request.session.modified = True
            return redirect("mobile_otp_login")
        request.customer = customer
        return view_func(request, *args, **kwargs)

    return _wrapped_view


def _active_variants_prefetch():
    return Prefetch(
        "variants",
        queryset=ProductVariant.objects.filter(is_active=True)
        .select_related("product")
        .prefetch_related(
            Prefetch(
                "variant_images",
                queryset=ProductImage.objects.filter(is_active=True).order_by("-is_primary", "sort_order", "id"),
            )
        )
        .order_by("id"),
    )


def home(request):
    ensure_session_key(request)

    banners = (
        Banner.objects.filter(is_active=True, banner_type="home")
        .select_related("website_setting")
        .order_by("order", "-created_at")
    )
    exclusive_banners = (
        Banner.objects.filter(is_active=True, banner_type="exclusive")
        .select_related("website_setting")
        .order_by("order", "-created_at")
    )
    festival_banners = (
        Banner.objects.filter(is_active=True, banner_type="festival")
        .select_related("website_setting")
        .order_by("order", "-created_at")
    )
    active_base = (
        get_active_products_qs()
        .select_related("category", "subcategory")
        .prefetch_related(_active_variants_prefetch())
    )
    new_products = active_base.filter(is_new_product=True).order_by("sort_order", "-created_at")[:8]
    popular_products = active_base.filter(is_popular=True).order_by("sort_order", "-created_at")[:8]
    featured_products = active_base.filter(is_featured=True).order_by("sort_order", "-created_at")[:4]
    newsletters = Newsletter.objects.filter(status="published").order_by("-datetime")[:3]
    home_categories = (
        ProductCategory.objects.filter(is_active=True)
        .annotate(
            active_product_count=Count(
                "products",
                filter=(
                    Q(products__is_active=True, products__status__in=["published", "out_of_stock"])
                    & (Q(products__subcategory__isnull=True) | Q(products__subcategory__is_active=True))
                ),
                distinct=True,
            )
        )
        .order_by("name")[:6]
    )

    context = {
        "new_products": new_products,
        "popular_products": popular_products,
        "featured_products": featured_products,
        "home_categories": home_categories,
        "banners": banners,
        "exclusive_banners": exclusive_banners,
        "festival_banners": festival_banners,
        "newsletters": newsletters,
        "is_home_page": True,
    }
    return render(request, "home/home.html", context)


def category_detail(request, slug=None):
    ensure_session_key(request)
    queryset = (
        get_active_products_qs()
        .select_related("category", "subcategory")
        .prefetch_related(_active_variants_prefetch())
    )
    category = None
    if slug:
        category = get_object_or_404(ProductCategory, slug=slug, is_active=True)
        queryset = queryset.filter(category=category)

    search_query = request.GET.get("search", "").strip()
    if search_query:
        queryset = queryset.filter(
            Q(name__icontains=search_query)
            | Q(description__icontains=search_query)
            | Q(productcode__icontains=search_query)
            | Q(category__name__icontains=search_query)
        )

    price_range = request.GET.get("price_range", "").strip()
    min_price = request.GET.get("min_price", "").strip()
    max_price = request.GET.get("max_price", "").strip()

    if price_range and "-" in price_range:
        low, high = price_range.split("-", 1)
        try:
            queryset = queryset.filter(dist_price__gte=Decimal(low))
            if high != "above":
                queryset = queryset.filter(dist_price__lte=Decimal(high))
        except Exception:
            pass
    else:
        if min_price:
            try:
                queryset = queryset.filter(dist_price__gte=Decimal(min_price))
            except Exception:
                pass
        if max_price:
            try:
                queryset = queryset.filter(dist_price__lte=Decimal(max_price))
            except Exception:
                pass

    sort_by = request.GET.get("sort", "").strip()
    if sort_by == "price_low":
        queryset = queryset.order_by("dist_price")
    elif sort_by == "price_high":
        queryset = queryset.order_by("-dist_price")
    elif sort_by == "newest":
        queryset = queryset.order_by("-created_at")
    elif sort_by == "popular":
        queryset = queryset.order_by("-is_popular", "-created_at")
    else:
        queryset = queryset.order_by("sort_order", "-created_at")

    paginator = Paginator(queryset, 9)
    page_number = request.GET.get("page")
    try:
        products = paginator.page(page_number)
    except PageNotAnInteger:
        products = paginator.page(1)
    except EmptyPage:
        products = paginator.page(paginator.num_pages)

    context = {
        "category": category,
        "products": products,
        "paginator": paginator,
        "is_paginated": products.has_other_pages(),
        "selected_price": price_range,
        "search_query": search_query,
        "sort_by": sort_by,
    }
    return render(request, "home/product_list.html", context)


def product_detail(request, slug):
    ensure_session_key(request)
    product = get_object_or_404(get_active_products_qs(), slug=slug)
    related_products = (
        get_active_products_qs()
        .filter(category=product.category)
        .exclude(id=product.id)
        .select_related("category", "subcategory")
        .prefetch_related(_active_variants_prefetch())[:4]
    )
    variants = product.variants.filter(is_active=True).order_by("id")
    requested_vid = request.GET.get("variant", "").strip()
    first_variant = None
    if requested_vid.isdigit():
        first_variant = variants.filter(pk=int(requested_vid)).first()
    if first_variant is None:
        first_variant = variants.filter(quantity__gt=0).first() or variants.first()
    images = product.images.filter(is_active=True).order_by("-is_primary", "sort_order", "id")
    reviews = product.reviews.filter(is_active=True).order_by("-created_at")
    avg_rating = reviews.aggregate(avg=Avg("rating"))["avg"] or product.rating or 5

    discount_percent = 0
    if product.mrp_price and product.dist_price:
        try:
            mrp_val = Decimal(str(product.mrp_price).replace(",", "").strip())
            if mrp_val > product.dist_price and mrp_val > 0:
                discount_percent = int(((mrp_val - product.dist_price) / mrp_val) * 100)
        except Exception:
            discount_percent = 0

    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        email = request.POST.get("email", "").strip()
        rating = request.POST.get("stars", "").strip()
        comment = request.POST.get("comment", "").strip()

        if not rating or not rating.isdigit() or not (1 <= int(rating) <= 5):
            messages.error(request, "Please select a valid star rating between 1 and 5.")
            return redirect("product_detail", slug=product.slug)

        if not name or not email or not comment:
            messages.error(request, "All review fields are required.")
            return redirect("product_detail", slug=product.slug)

        Review.objects.create(
            product=product,
            name=name,
            email=email,
            rating=int(rating),
            comment=comment,
        )
        messages.success(request, "Your review has been submitted successfully!")
        return redirect("product_detail", slug=product.slug)

    return render(
        request,
        "home/product_detail.html",
        {
            "product": product,
            "variants": variants,
            "first_variant": first_variant,
            "images": images,
            "related_products": related_products,
            "reviews": reviews,
            "avg_rating": round(float(avg_rating), 1),
            "discount_percent": discount_percent,
        },
    )


def product_quick_view(request, slug):
    product = get_object_or_404(get_active_products_qs(), slug=slug)
    variants = (
        product.variants.filter(is_active=True)
        .select_related("product")
        .prefetch_related(
            Prefetch(
                "variant_images",
                queryset=ProductImage.objects.filter(is_active=True).order_by("-is_primary", "sort_order", "id"),
            )
        )
        .order_by("id")
    )
    first_variant = variants.filter(quantity__gt=0).first() or variants.first()
    images = product.images.filter(is_active=True).order_by("-is_primary", "sort_order", "id")
    return render(
        request,
        "home/partials/quick_view.html",
        {
            "product": product,
            "variants": variants,
            "first_variant": first_variant,
            "images": images,
        },
    )


@require_POST
def add_to_cart(request, slug):
    product = get_object_or_404(get_active_products_qs(), slug=slug)
    is_ajax = (
        request.POST.get("ptype") == "pdlist"
        or request.headers.get("X-Requested-With") == "XMLHttpRequest"
    )

    try:
        quantity = int(request.POST.get("quantity", 1))
        if quantity < 1:
            raise ValueError
    except (ValueError, TypeError):
        if is_ajax:
            return JsonResponse({"success": False, "message": "Please select a valid quantity."}, status=400)
        messages.error(request, "Please select a valid quantity.")
        return redirect("product_detail", slug=slug)

    variant_id = request.POST.get("variant_id", "").strip()
    variant = None
    if variant_id:
        variant = ProductVariant.objects.filter(id=variant_id, product=product, is_active=True).first()
        if variant is None:
            if is_ajax:
                return JsonResponse({"success": False, "message": "Selected variant is currently unavailable."}, status=400)
            messages.error(request, "Selected variant is currently unavailable.")
            return redirect("product_detail", slug=slug)
    else:
        variant = product.default_active_variant

    if product.variants.exists() and variant is None:
        if is_ajax:
            return JsonResponse({"success": False, "message": "This product is currently unavailable."}, status=400)
        messages.error(request, "This product is currently unavailable.")
        return redirect("shop")

    available_qty = (variant.quantity or 0) if variant is not None else product.available_stock
    if product.is_out_of_stock or available_qty <= 0:
        if is_ajax:
            return JsonResponse({"success": False, "message": "Sorry, this product is currently Out of Stock."}, status=400)
        messages.error(request, "Sorry, this product is currently Out of Stock.")
        return redirect("product_detail", slug=slug)

    session_key = ensure_session_key(request)
    customer = get_current_customer(request)

    sku_value = (variant.sku if variant else product.productcode or f"SKU-{product.pk}")[:50]
    variant_parts = (
        [p for p in [(variant.color or "").strip(), (variant.size or "").strip()] if p]
        if variant
        else []
    )
    item_display_name = (f"{product.name} ({', '.join(variant_parts)})" if variant_parts else product.name)[:255]
    unit_price = product.dist_price or Decimal("0.00")

    with transaction.atomic():
        order_qs = Order.objects.select_for_update().filter(
            order_status="PENDING",
            payment_status="UNPAID",
        )
        if customer:
            order = order_qs.filter(customer=customer).order_by("-created_at").first()
        else:
            order = order_qs.filter(session_key=session_key, customer__isnull=True).order_by("-created_at").first()

        existing_qty = 0
        if order is not None:
            existing_item = OrderItem.objects.filter(
                order=order, product=product, product_sku=sku_value
            ).first()
            if existing_item:
                existing_qty = existing_item.quantity or 0

        if existing_qty + quantity > available_qty:
            msg = f"Only {available_qty} unit(s) available in stock."
            if is_ajax:
                return JsonResponse({"success": False, "message": msg}, status=400)
            messages.error(request, msg)
            return redirect("product_detail", slug=slug)

        if order is None:
            order = Order.objects.create(
                customer=customer,
                session_key=session_key,
                order_number=f"KAYA-{timezone.now().year}-{uuid.uuid4().hex[:8].upper()}",
                shipping_address="",
                billing_address="",
                subtotal=Decimal("0.00"),
                tax_amount=Decimal("0.00"),
                shipping_fee=Decimal("0.00"),
                discount_amount=Decimal("0.00"),
                total_amount=Decimal("0.00"),
                order_status="PENDING",
                payment_status="UNPAID",
            )

        item = OrderItem.objects.filter(
            order=order, product=product, product_sku=sku_value
        ).first()
        if item:
            item.quantity += quantity
            item.product_name = item_display_name
            item.save()
        else:
            OrderItem.objects.create(
                order=order,
                product=product,
                product_name=item_display_name,
                product_sku=sku_value,
                unit_price=unit_price,
                quantity=quantity,
                total_price=unit_price * quantity,
            )

        recalculate_order_totals(order)

    request.session["current_order_id"] = order.id

    if is_ajax:
        items = list(
            order.items.select_related("product").prefetch_related(
                "product__variants__variant_images"
            )
        )
        mini_cart_html = render_to_string(
            "includes/mini_cart_menu.html",
            {
                "cart_items": items,
                "cart_item_count": len(items),
                "total_amount": order.total_amount,
            },
            request=request,
        )
        return JsonResponse({
            "success": True,
            "message": f"'{item_display_name}' added to your cart.",
            "cart_item_count": len(items),
            "total_quantity": sum(i.quantity for i in items),
            "total_amount": str(order.total_amount),
            "mini_cart_html": mini_cart_html,
        })

    if request.POST.get("action_type") == "buy_now":
        return redirect("checkout")

    messages.success(request, f"'{item_display_name}' added to your cart!")
    return redirect("cart_view")


def cart_view(request):
    order = get_active_cart_order(request, prefetch=True)
    if order:
        removed = prune_inactive_cart_items(order)
        if removed:
            messages.warning(request, f"Removed unavailable item(s) from your cart: {', '.join(removed)}.")
            order = get_active_cart_order(request, prefetch=True)
        if order:
            recalculate_order_totals(order)
    return render(request, "cart/cart.html", {"order": order})


@require_POST
def update_cart(request):
    order = get_active_cart_order(request, prefetch=False)
    if not order:
        messages.error(request, "Your cart was not found.")
        return redirect("cart_view")

    try:
        with transaction.atomic():
            locked_order = Order.objects.select_for_update().get(pk=order.pk)
            prune_inactive_cart_items(locked_order)
            items = list(locked_order.items.select_for_update().all())

            for item in items:
                key = f"quantity_{item.id}"
                if key not in request.POST:
                    continue
                try:
                    qty = int(request.POST.get(key))
                except (TypeError, ValueError):
                    messages.error(request, f"Invalid quantity for {item.product_name}.")
                    return redirect("cart_view")

                if qty < 1:
                    messages.error(request, "Quantity must be at least 1.")
                    return redirect("cart_view")

                variant = ProductVariant.objects.filter(
                    product=item.product, sku=item.product_sku
                ).first()
                max_avail = (variant.quantity or 0) if variant is not None else item.product.available_stock
                if item.product.is_out_of_stock or max_avail <= 0:
                    messages.error(request, f"'{item.product_name}' is now Out of Stock.")
                    return redirect("cart_view")
                if qty > max_avail:
                    messages.error(request, f"Only {max_avail} unit(s) available for '{item.product_name}'.")
                    return redirect("cart_view")

                if item.quantity != qty:
                    item.quantity = qty
                    item.save()

            recalculate_order_totals(locked_order)
    except Exception:
        messages.error(request, "Unable to update your cart. Please try again.")
        return redirect("cart_view")

    messages.success(request, "Cart updated successfully.")
    return redirect("cart_view")


@require_POST
def remove_cart_item(request, item_id):
    order = get_active_cart_order(request, prefetch=False)
    if not order:
        return JsonResponse({"success": False, "message": "Cart not found."}, status=404)

    with transaction.atomic():
        item = get_object_or_404(OrderItem, id=item_id, order=order)
        item.delete()
        recalculate_order_totals(order)

    remaining_items = list(order.items.all())
    total_quantity = sum(row.quantity or 0 for row in remaining_items)

    return JsonResponse({
        "success": True,
        "message": "Item removed from cart.",
        "cart_item_count": len(remaining_items),
        "total_quantity": total_quantity,
        "subtotal": str(order.subtotal),
        "total_amount": str(order.total_amount),
    })


@customer_login_required
def checkout_view(request):
    customer = request.customer
    session_key = ensure_session_key(request)

    # Link any guest cart created before login
    Order.objects.filter(
        session_key=session_key,
        customer__isnull=True,
        order_status="PENDING",
        payment_status="UNPAID",
    ).update(customer=customer)

    order = get_active_cart_order(request, prefetch=True)
    if order:
        removed = prune_inactive_cart_items(order)
        if removed:
            messages.warning(request, f"Removed unavailable item(s) from your cart: {', '.join(removed)}.")
            order = get_active_cart_order(request, prefetch=True)

    if not order or not getattr(order, "prefetched_items", None):
        messages.warning(request, "Your cart is empty. Add items before checking out.")
        return redirect("cart_view")

    recalculate_order_totals(order)

    saved_addresses, default_address, default_full_name = get_customer_saved_addresses(customer)

    context = {
        "order": order,
        "customer": customer,
        "saved_addresses": saved_addresses[:6],
        "default_address": default_address,
        "default_full_name": default_full_name,
    }
    return render(request, "orders/checkout.html", context)


def aboutus(request):
    page = InformationPage.objects.filter(slug="about-us", is_active=True).first()
    return render(request, "about/about.html", {"page": page})


def policy_page(request, slug):
    page = get_object_or_404(InformationPage, slug=slug, is_active=True)
    return render(request, "site_settings/info_page_detail.html", {"page": page})


def contactus(request):
    page = InformationPage.objects.filter(slug="contact-us", is_active=True).first()
    site_setting = WebsiteSetting.objects.first()

    addr_parts = []
    if site_setting:
        addr = (site_setting.address or "").strip()
        city = (site_setting.city or "").strip()
        if addr:
            addr_parts.append(addr)
        if city and city.lower() not in addr.lower():
            addr_parts.append(city)
    company_address = ", ".join(addr_parts) or "Anita Park, A-207, Hendrepada, Badlapur (W), Thane, Maharashtra 421503"
    map_query = quote_plus(company_address)

    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        email = request.POST.get("email", "").strip()
        phone = request.POST.get("phone", "").strip()
        subject = request.POST.get("subject", "").strip() or "Storefront Inquiry"
        message_text = request.POST.get("message", "") or request.POST.get("note", "")
        message_text = message_text.strip()

        if not name or not email or not message_text:
            messages.error(request, "Please fill in your name, email, and message.")
            return redirect("contact-us")

        ContactMessage.objects.create(
            name=name,
            email=email,
            phone=phone,
            subject=subject,
            message=message_text,
        )
        messages.success(request, "Thank you for contacting Kaya Fashion! Our team will respond shortly.")
        return redirect("contact-us")

    return render(
        request,
        "about/contactus.html",
        {
            "page": page,
            "company_address": company_address,
            "map_query": map_query,
        },
    )
