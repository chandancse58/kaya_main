from decimal import Decimal
from django.db.models import Prefetch, Q
from accounts.models import Address, Customer
from orders.models import Order, OrderItem
from products.models import CustomerAddresses, Product, ProductVariant


def get_active_products_qs():
    """Return storefront-visible active products (including out_of_stock to display badge)."""
    return Product.objects.filter(
        status__in=["published", "out_of_stock"],
        is_active=True,
        category__is_active=True,
    ).filter(
        Q(subcategory__isnull=True) | Q(subcategory__is_active=True)
    )


def prune_inactive_cart_items(order):
    """Remove any cart items whose product/category/subcategory became inactive."""
    if not order:
        return []
    removed_names = []
    for item in list(order.items.select_related("product", "product__category", "product__subcategory")):
        prod = item.product
        sub_ok = True if not prod.subcategory_id else bool(prod.subcategory.is_active)
        if not (prod.is_active and prod.status in ("published", "out_of_stock") and prod.category.is_active and sub_ok):
            removed_names.append(item.product_name)
            item.delete()
    if removed_names:
        recalculate_order_totals(order)
    return removed_names


def deduct_order_stock(order):
    """Deduct variant and product stock quantities once when an order completes."""
    if not order or order.stock_deducted:
        return False

    for item in order.items.select_related("product"):
        product = Product.objects.select_for_update().get(pk=item.product_id)
        ordered_qty = max(0, item.quantity or 0)
        if ordered_qty <= 0:
            continue

        variant = None
        if item.product_sku:
            variant = ProductVariant.objects.select_for_update().filter(
                product=product, sku=item.product_sku
            ).first()

        if variant is not None:
            variant.quantity = max(0, (variant.quantity or 0) - ordered_qty)
            variant.save(update_fields=["quantity"])
            new_qty = sum(
                max(0, v.quantity or 0)
                for v in ProductVariant.objects.filter(product=product, is_active=True)
            )
        else:
            new_qty = max(0, product.parsed_quantity - ordered_qty)

        product.quantity = str(new_qty)
        product.is_stock = new_qty > 0
        if new_qty <= 0:
            product.status = "out_of_stock"
        product.save(update_fields=["quantity", "is_stock", "status", "updated_at"])

    order.stock_deducted = True
    order.save(update_fields=["stock_deducted", "updated_at"])
    return True


def restore_order_stock(order):
    """Restore variant and product stock quantities when a deducted order is cancelled/refunded."""
    if not order or not order.stock_deducted:
        return False

    for item in order.items.select_related("product"):
        product = Product.objects.select_for_update().get(pk=item.product_id)
        restored_qty = max(0, item.quantity or 0)
        if restored_qty <= 0:
            continue

        variant = None
        if item.product_sku:
            variant = ProductVariant.objects.select_for_update().filter(
                product=product, sku=item.product_sku
            ).first()

        if variant is not None:
            variant.quantity = (variant.quantity or 0) + restored_qty
            variant.save(update_fields=["quantity"])
            new_qty = sum(
                max(0, v.quantity or 0)
                for v in ProductVariant.objects.filter(product=product, is_active=True)
            )
        else:
            new_qty = product.parsed_quantity + restored_qty

        product.quantity = str(new_qty)
        product.is_stock = new_qty > 0
        if new_qty > 0 and product.status == "out_of_stock":
            product.status = "published"
        product.save(update_fields=["quantity", "is_stock", "status", "updated_at"])

    order.stock_deducted = False
    order.save(update_fields=["stock_deducted", "updated_at"])
    return True


def get_current_customer(request):
    """
    Resolve the currently logged-in non-superuser Customer from Django auth
    or session keys (customer_id, customer_mobile, or customer_email).
    """
    customer = None
    if request.user.is_authenticated:
        if request.user.is_superuser:
            return None
        if isinstance(request.user, Customer) and request.user.is_active:
            customer = request.user
        else:
            customer = Customer.objects.filter(
                pk=request.user.pk, is_active=True, is_superuser=False
            ).first()

    if customer is None:
        customer_id = request.session.get("customer_id")
        if customer_id:
            customer = Customer.objects.filter(
                pk=customer_id, is_active=True, is_superuser=False
            ).first()

    if customer is None:
        session_mobile = (request.session.get("customer_mobile") or "").strip()
        if session_mobile:
            customer = Customer.objects.filter(
                mobile=session_mobile, is_active=True, is_superuser=False
            ).first()

    if customer is None:
        session_email = (request.session.get("customer_email") or "").strip()
        if session_email:
            customer = Customer.objects.filter(
                email__iexact=session_email, is_active=True, is_superuser=False
            ).first()

    if customer and request.session.get("customer_id") != customer.pk:
        request.session["customer_id"] = customer.pk
        request.session["customer_username"] = customer.username
        request.session["customer_mobile"] = customer.mobile
        request.session["customer_email"] = customer.email
        request.session["customer_first_name"] = customer.first_name or customer.username

    return customer


def get_customer_saved_addresses(customer):
    """
    Return deduplicated saved addresses mapped to `customer` across both
    `customer_addresses` (accounts.Address) and `products_customeraddresses`
    (products.CustomerAddresses) using customer_id, unique mobile, and email.
    """
    if not customer:
        return [], None, ""

    # Determine best display name from customer or latest CustomerAddresses record
    c_addr_qs = CustomerAddresses.objects.filter(
        Q(customer_id=customer.pk)
        | (Q(phone=customer.mobile) if customer.mobile else Q(pk__in=[]))
        | (Q(email__iexact=customer.email) if customer.email else Q(pk__in=[]))
    ).order_by("-is_default", "-created_at")

    latest_named = c_addr_qs.exclude(full_name="").first()
    best_name = (
        customer.get_full_name().strip()
        or (latest_named.full_name.strip() if latest_named else "")
        or customer.username
    )

    saved_addresses = []
    seen_keys = set()

    for addr in Address.objects.filter(customer=customer).order_by("-is_default", "-id"):
        key = (addr.address_line.strip().lower(), addr.pincode.strip())
        if key not in seen_keys:
            seen_keys.add(key)
            saved_addresses.append({
                "id": f"addr-{addr.pk}",
                "source": "customer_addresses",
                "full_name": best_name,
                "phone": customer.mobile,
                "email": customer.email,
                "address_line": addr.address_line,
                "city": addr.city,
                "state": addr.state,
                "pincode": addr.pincode,
                "is_default": addr.is_default,
            })

    for c_addr in c_addr_qs:
        key = (c_addr.address.strip().lower(), c_addr.pincode.strip())
        if key not in seen_keys:
            seen_keys.add(key)
            saved_addresses.append({
                "id": f"caddr-{c_addr.pk}",
                "source": "products_customeraddresses",
                "full_name": (c_addr.full_name or "").strip() or best_name,
                "phone": (c_addr.phone or "").strip() or customer.mobile,
                "email": (c_addr.email or "").strip() or customer.email,
                "address_line": c_addr.address,
                "city": c_addr.city,
                "state": c_addr.state,
                "pincode": c_addr.pincode,
                "is_default": c_addr.is_default,
            })

    default_address = saved_addresses[0] if saved_addresses else None
    default_full_name = (
        (default_address["full_name"] if default_address else "")
        or best_name
    )
    return saved_addresses, default_address, default_full_name


def ensure_session_key(request):
    """Ensure the current request has a persisted session key."""
    if not request.session.session_key:
        request.session.create()
    return request.session.session_key


def merge_guest_cart_to_customer(guest_session_key, customer):
    """
    Attach any pending unpaid guest cart from `guest_session_key` to `customer`.
    If the customer already has a pending cart, merge items into the newest one.
    """
    if not customer or not guest_session_key:
        return 0

    guest_orders = list(
        Order.objects.filter(
            session_key=guest_session_key,
            customer__isnull=True,
            order_status="PENDING",
            payment_status="UNPAID",
        ).order_by("-created_at")
    )
    if not guest_orders:
        return 0

    customer_order = (
        Order.objects.filter(
            customer=customer,
            order_status="PENDING",
            payment_status="UNPAID",
        )
        .order_by("-created_at")
        .first()
    )

    if customer_order is None:
        primary_guest = guest_orders[0]
        primary_guest.customer = customer
        primary_guest.save(update_fields=["customer", "updated_at"])
        customer_order = primary_guest
        remaining_guest = guest_orders[1:]
    else:
        remaining_guest = guest_orders

    for g_order in remaining_guest:
        for item in g_order.items.all():
            existing = customer_order.items.filter(
                product=item.product, product_sku=item.product_sku
            ).first()
            if existing:
                existing.quantity += item.quantity
                existing.save()
            else:
                item.order = customer_order
                item.save()
        g_order.delete()

    recalculate_order_totals(customer_order)
    return len(guest_orders)


def get_active_cart_order(request, prefetch=True):
    """
    Return the active PENDING/UNPAID cart Order for the current customer or guest.
    """
    session_key = ensure_session_key(request)
    customer = get_current_customer(request)

    orders = Order.objects.filter(
        order_status="PENDING",
        payment_status="UNPAID",
    )

    if customer:
        orders = orders.filter(customer=customer)
    elif not request.user.is_authenticated:
        orders = orders.filter(session_key=session_key, customer__isnull=True)
    else:
        # Superuser browsing storefront without customer cart
        return None

    if prefetch:
        orders = orders.prefetch_related(
            Prefetch(
                "items",
                queryset=OrderItem.objects.select_related(
                    "product", "product__category"
                ).prefetch_related("product__variants__variant_images"),
                to_attr="prefetched_items",
            )
        )

    return orders.order_by("-created_at").first()


def recalculate_order_totals(order):
    """Recalculate subtotal, coupon discount, and total_amount for an Order."""
    if not order:
        return order

    items = list(order.items.all())
    subtotal = sum(
        (item.total_price or Decimal("0.00") for item in items),
        Decimal("0.00"),
    )

    discount_amount = Decimal("0.00")
    if getattr(order, "coupon", None):
        is_valid, _ = order.coupon.is_valid(cart_total=subtotal)
        if is_valid:
            discount_amount = order.coupon.calculate_discount(subtotal)
        else:
            order.coupon = None

    tax_amount = order.tax_amount or Decimal("0.00")
    shipping_fee = order.shipping_fee or Decimal("0.00")
    total_amount = max(
        subtotal + tax_amount + shipping_fee - discount_amount,
        Decimal("0.00"),
    )

    order.subtotal = subtotal
    order.discount_amount = discount_amount
    order.total_amount = total_amount
    order.save(
        update_fields=[
            "coupon",
            "subtotal",
            "discount_amount",
            "total_amount",
            "updated_at",
        ]
    )
    return order
