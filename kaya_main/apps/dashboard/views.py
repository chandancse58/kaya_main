import json
from datetime import timedelta
from decimal import Decimal
from functools import wraps

from django.contrib import messages
from django.contrib.auth import authenticate, login as auth_login, logout as auth_logout
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncDate
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import Address, Customer
from contact.models import ContactMessage
from newsletters.forms import NewsletterForm
from newsletters.models import Newsletter, NewsletterSubscriber
from orders.forms import CouponForm
from orders.models import Coupon, Order, OrderItem, Payment
from products.forms import (
    ProductCategoryForm,
    ProductForm,
    ProductSubCategoryForm,
    VariantFormSet,
)
from products.models import (
    Product,
    ProductCategory,
    ProductImage,
    ProductSubCategory,
    ProductVariant,
    Review,
)
from site_settings.models import Banner, InformationPage, WebsiteSetting
from home.utils import deduct_order_stock, restore_order_stock
from .documents import generate_invoice_pdf, generate_label_pdf, render_code39_svg
from .forms import (
    DashboardBannerForm,
    DashboardInfoPageForm,
    DashboardSiteSettingForm,
    OrderUpdateForm,
)


def staff_required(view_func):
    """Require an authenticated staff/superuser account for the Admin Panel."""

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated or not request.user.is_staff:
            messages.warning(request, "Please sign in with an administrator account to access the Admin Panel.")
            login_url = reverse("dashboard_login")
            full_path = request.get_full_path()
            if full_path and full_path != reverse("dashboard_home"):
                return redirect(f"{login_url}?next={full_path}")
            return redirect(login_url)
        return view_func(request, *args, **kwargs)

    return _wrapped


def _placed_orders_qs():
    """Return real placed orders (excluding empty guest/unsubmitted carts)."""
    return Order.objects.exclude(
        order_status="PENDING", payment_status="UNPAID", billing_address=""
    )


def dashboard_login(request):
    if request.user.is_authenticated and request.user.is_staff:
        return redirect("dashboard_home")

    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        user = authenticate(request, username=username, password=password)
        if user and user.is_active and user.is_staff:
            auth_login(request, user)
            messages.success(request, f"Welcome to Kaya Admin, {user.first_name or user.username}!")
            next_url = request.GET.get("next") or "dashboard_home"
            return redirect(next_url)
        messages.error(request, "Invalid administrator credentials or insufficient permissions.")

    return render(request, "dashboard/login.html")


def dashboard_logout(request):
    auth_logout(request)
    messages.info(request, "You have signed out of the Admin Panel.")
    return redirect("dashboard_login")


@staff_required
def dashboard_home(request):
    placed_orders = _placed_orders_qs()
    paid_orders = placed_orders.filter(payment_status="PAID")

    total_revenue = paid_orders.aggregate(total=Sum("total_amount"))["total"] or Decimal("0.00")
    total_orders = placed_orders.count()
    pending_orders = placed_orders.filter(order_status__in=["PENDING", "PROCESSING"]).count()
    total_customers = Customer.objects.filter(is_superuser=False, is_staff=False).count()
    total_products = Product.objects.count()
    published_products = Product.objects.filter(status="published").count()
    unread_inquiries = ContactMessage.objects.filter(is_resolved=False).count()
    low_stock_variants = (
        ProductVariant.objects.select_related("product")
        .filter(is_active=True, quantity__lte=5)
        .order_by("quantity")[:8]
    )

    # Revenue over last 14 days
    today = timezone.localdate()
    start_date = today - timedelta(days=13)
    daily_qs = (
        placed_orders.filter(created_at__date__gte=start_date)
        .annotate(day=TruncDate("created_at"))
        .values("day")
        .annotate(revenue=Sum("total_amount"), orders=Count("id"))
        .order_by("day")
    )
    daily_map = {entry["day"]: entry for entry in daily_qs}
    chart_labels = []
    chart_revenue = []
    chart_orders = []
    for offset in range(14):
        d = start_date + timedelta(days=offset)
        entry = daily_map.get(d)
        chart_labels.append(d.strftime("%d %b"))
        chart_revenue.append(float(entry["revenue"]) if entry and entry["revenue"] else 0.0)
        chart_orders.append(int(entry["orders"]) if entry else 0)

    # Order status distribution
    status_counts_qs = placed_orders.values("order_status").annotate(count=Count("id"))
    status_labels = [row["order_status"] for row in status_counts_qs]
    status_values = [row["count"] for row in status_counts_qs]

    recent_orders = (
        placed_orders.select_related("customer")
        .prefetch_related("payments")
        .order_by("-created_at")[:8]
    )

    top_products = (
        OrderItem.objects.filter(order__in=placed_orders)
        .values("product__id", "product__name", "product__slug")
        .annotate(units_sold=Sum("quantity"), revenue=Sum("total_price"))
        .order_by("-units_sold")[:5]
    )

    context = {
        "total_revenue": total_revenue,
        "total_orders": total_orders,
        "pending_orders": pending_orders,
        "total_customers": total_customers,
        "total_products": total_products,
        "published_products": published_products,
        "unread_inquiries": unread_inquiries,
        "low_stock_variants": low_stock_variants,
        "recent_orders": recent_orders,
        "top_products": top_products,
        "chart_labels_json": json.dumps(chart_labels),
        "chart_revenue_json": json.dumps(chart_revenue),
        "chart_orders_json": json.dumps(chart_orders),
        "status_labels_json": json.dumps(status_labels or ["No Orders"]),
        "status_values_json": json.dumps(status_values or [1]),
        "active_nav": "overview",
    }
    return render(request, "dashboard/index.html", context)


# ==========================================
# PRODUCTS MANAGEMENT
# ==========================================

@staff_required
def dashboard_products(request):
    qs = Product.objects.select_related("category", "subcategory").prefetch_related("variants")
    q = request.GET.get("q", "").strip()
    cat_id = request.GET.get("category", "").strip()
    status = request.GET.get("status", "").strip()
    active_filter = request.GET.get("active", "").strip()

    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(productcode__icontains=q))
    if cat_id:
        qs = qs.filter(category_id=cat_id)
    if status:
        qs = qs.filter(status=status)
    if active_filter == "1":
        qs = qs.filter(is_active=True)
    elif active_filter == "0":
        qs = qs.filter(is_active=False)

    paginator = Paginator(qs.order_by("-created_at"), 15)
    products = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "dashboard/products/list.html",
        {
            "products": products,
            "categories": ProductCategory.objects.all(),
            "q": q,
            "selected_category": cat_id,
            "selected_status": status,
            "selected_active": active_filter,
            "active_nav": "products",
        },
    )


def _toggle_active_flag(request, model_cls, pk, redirect_name, label):
    obj = get_object_or_404(model_cls, pk=pk)
    obj.is_active = not bool(obj.is_active)
    obj.save(update_fields=["is_active"])
    state_txt = "activated (is_active=1)" if obj.is_active else "deactivated (is_active=0)"
    messages.success(request, f"{label} '{obj}' {state_txt}.")
    return redirect(redirect_name)


@staff_required
@require_POST
def dashboard_product_toggle_active(request, pk):
    return _toggle_active_flag(request, Product, pk, "dashboard_products", "Product")


@staff_required
@require_POST
def dashboard_category_toggle_active(request, pk):
    return _toggle_active_flag(request, ProductCategory, pk, "dashboard_categories", "Category")


@staff_required
@require_POST
def dashboard_subcategory_toggle_active(request, pk):
    return _toggle_active_flag(request, ProductSubCategory, pk, "dashboard_categories", "Subcategory")


@staff_required
def dashboard_product_form(request, pk=None):
    product = get_object_or_404(Product, pk=pk) if pk else None
    is_edit = product is not None

    if request.method == "POST":
        form = ProductForm(request.POST, request.FILES, instance=product)
        formset = VariantFormSet(request.POST, request.FILES, instance=product)
        if form.is_valid() and formset.is_valid():
            with transaction.atomic():
                saved_product = form.save()

                # Save variants & track form row index -> saved ProductVariant instance
                row_to_variant = {}
                for idx, vf in enumerate(formset.forms):
                    if not vf.cleaned_data:
                        continue
                    if vf.cleaned_data.get("DELETE"):
                        if vf.instance.pk:
                            vf.instance.delete()
                        continue
                    if not vf.has_changed() and not vf.instance.pk:
                        continue
                    variant = vf.save(commit=False)
                    variant.product = saved_product
                    variant.category = saved_product.category
                    variant.save()
                    row_to_variant[idx] = variant

                valid_variants = {v.pk: v for v in saved_product.variants.all()}

                # Update variant color, sort order & default selection on existing gallery images
                for img in saved_product.images.all():
                    update_fields = []
                    v_field = f"image_variant_{img.pk}"
                    if v_field in request.POST:
                        raw_vid = request.POST.get(v_field, "").strip()
                        new_vid = int(raw_vid) if raw_vid.isdigit() and int(raw_vid) in valid_variants else None
                        if img.variant_id != new_vid:
                            img.variant_id = new_vid
                            update_fields.append("variant")

                    s_field = f"image_sort_{img.pk}"
                    if s_field in request.POST:
                        try:
                            new_sort = int(request.POST.get(s_field, "0"))
                        except ValueError:
                            new_sort = img.sort_order
                        if img.sort_order != new_sort:
                            img.sort_order = new_sort
                            update_fields.append("sort_order")

                    a_present = f"image_active_present_{img.pk}"
                    if a_present in request.POST:
                        new_active = request.POST.get(f"image_active_{img.pk}") == "on"
                        if img.is_active != new_active:
                            img.is_active = new_active
                            update_fields.append("is_active")

                    if update_fields:
                        img.save(update_fields=update_fields)

                # Apply default image radio selections per variant scope (and shared scope)
                default_keys = {"shared": None, **{str(vid): vid for vid in valid_variants}}
                for scope_key, scope_vid in default_keys.items():
                    selected_id = request.POST.get(f"default_image_for_{scope_key}", "").strip()
                    if selected_id.isdigit():
                        sel_pk = int(selected_id)
                        scope_qs = saved_product.images.filter(variant_id=scope_vid) if scope_vid else saved_product.images.filter(variant__isnull=True)
                        if scope_qs.filter(pk=sel_pk).exists():
                            scope_qs.exclude(pk=sel_pk).update(is_primary=False)
                            scope_qs.filter(pk=sel_pk).update(is_primary=True)

                def _resolve_upload_variant(target_val: str):
                    target_val = (target_val or "").strip()
                    if target_val.startswith("variant:"):
                        vid_str = target_val.split(":", 1)[1]
                        if vid_str.isdigit():
                            return valid_variants.get(int(vid_str))
                    elif target_val.startswith("row:"):
                        row_str = target_val.split(":", 1)[1]
                        if row_str.isdigit():
                            return row_to_variant.get(int(row_str))
                    return None

                # Direct per-variant-row file uploads (`variant_row_files_<idx>`)
                sort_cursor = saved_product.images.count()
                for row_idx, variant_obj in sorted(row_to_variant.items()):
                    row_files = request.FILES.getlist(f"variant_row_files_{row_idx}")
                    if not row_files:
                        continue
                    has_primary = saved_product.images.filter(variant=variant_obj, is_primary=True).exists()
                    for f_idx, f in enumerate(row_files):
                        sort_cursor += 1
                        make_primary = (f_idx == 0) and (not has_primary)
                        ProductImage.objects.create(
                            product=saved_product,
                            variant=variant_obj,
                            image=f,
                            alt_text=f"{saved_product.name} - {variant_obj.color}" if variant_obj.color else saved_product.name,
                            sort_order=sort_cursor,
                            is_primary=make_primary,
                        )
                        if make_primary:
                            has_primary = True

                # Process color-variant grouped gallery uploads
                batch_indices = set()
                for key in list(request.POST.keys()) + list(request.FILES.keys()):
                    for prefix_key in ("upload_batch_target_", "upload_batch_files_"):
                        if key.startswith(prefix_key):
                            suffix = key[len(prefix_key):]
                            if suffix.isdigit():
                                batch_indices.add(int(suffix))

                for b_idx in sorted(batch_indices):
                    files_list = request.FILES.getlist(f"upload_batch_files_{b_idx}")
                    if not files_list:
                        continue
                    target_variant = _resolve_upload_variant(request.POST.get(f"upload_batch_target_{b_idx}", ""))
                    set_first_default = request.POST.get(f"upload_batch_default_{b_idx}") == "on"
                    scope_has_primary = saved_product.images.filter(
                        variant=target_variant, is_primary=True
                    ).exists()
                    for f_idx, f in enumerate(files_list):
                        sort_cursor += 1
                        make_primary = (f_idx == 0) and (set_first_default or not scope_has_primary)
                        ProductImage.objects.create(
                            product=saved_product,
                            variant=target_variant,
                            image=f,
                            alt_text=f"{saved_product.name} - {target_variant.color}" if target_variant and target_variant.color else saved_product.name,
                            sort_order=sort_cursor,
                            is_primary=make_primary,
                        )
                        if make_primary:
                            scope_has_primary = True

                # Legacy single-field fallback if gallery_images was posted directly
                legacy_files = request.FILES.getlist("gallery_images")
                if legacy_files:
                    legacy_has_primary = saved_product.images.filter(variant__isnull=True, is_primary=True).exists()
                    for idx, f in enumerate(legacy_files):
                        sort_cursor += 1
                        make_primary = (idx == 0) and (not legacy_has_primary)
                        ProductImage.objects.create(
                            product=saved_product,
                            image=f,
                            sort_order=sort_cursor,
                            is_primary=make_primary,
                        )
                        if make_primary:
                            legacy_has_primary = True

            messages.success(
                request,
                f"Product '{saved_product.name}' {'updated' if is_edit else 'created'} successfully.",
            )
            if request.POST.get("save_action") == "continue":
                return redirect("dashboard_product_edit", pk=saved_product.pk)
            return redirect("dashboard_products")
        messages.error(request, "Please fix the validation errors in the product or variant fields below.")
    else:
        form = ProductForm(instance=product)
        formset = VariantFormSet(instance=product)

    gallery_images = (
        product.images.select_related("variant").order_by("variant_id", "-is_primary", "sort_order", "id")
        if product
        else []
    )
    product_variants = product.variants.all().order_by("id") if product else []
    return render(
        request,
        "dashboard/products/form.html",
        {
            "form": form,
            "formset": formset,
            "product": product,
            "product_variants": product_variants,
            "gallery_images": gallery_images,
            "is_edit": is_edit,
            "active_nav": "products",
        },
    )


@staff_required
@require_POST
def dashboard_product_delete(request, pk):
    product = get_object_or_404(Product, pk=pk)
    name = product.name
    try:
        product.delete()
        messages.success(request, f"Product '{name}' deleted.")
    except Exception:
        product.status = "draft"
        product.save(update_fields=["status"])
        messages.warning(
            request,
            f"Product '{name}' has existing orders and could not be deleted; moved to Draft instead.",
        )
    return redirect("dashboard_products")


@staff_required
@require_POST
def dashboard_product_image_delete(request, image_id):
    img = get_object_or_404(ProductImage, pk=image_id)
    product_id = img.product_id
    img.delete()
    messages.success(request, "Gallery image removed.")
    return redirect("dashboard_product_edit", pk=product_id)


# ==========================================
# CATEGORIES & SUBCATEGORIES
# ==========================================

@staff_required
def dashboard_categories(request):
    categories = ProductCategory.objects.annotate(
        product_count=Count("products", distinct=True),
        sub_count=Count("subcategories", distinct=True),
    ).order_by("name")
    subcategories = ProductSubCategory.objects.select_related("category").order_by("category__name", "name")
    return render(
        request,
        "dashboard/categories/list.html",
        {
            "categories": categories,
            "subcategories": subcategories,
            "active_nav": "categories",
        },
    )


@staff_required
def dashboard_category_form(request, pk=None):
    category = get_object_or_404(ProductCategory, pk=pk) if pk else None
    if request.method == "POST":
        form = ProductCategoryForm(request.POST, request.FILES, instance=category)
        if form.is_valid():
            cat = form.save()
            messages.success(request, f"Category '{cat.name}' saved.")
            return redirect("dashboard_categories")
    else:
        form = ProductCategoryForm(instance=category)
    return render(
        request,
        "dashboard/categories/form.html",
        {"form": form, "category": category, "active_nav": "categories"},
    )


@staff_required
@require_POST
def dashboard_category_delete(request, pk):
    category = get_object_or_404(ProductCategory, pk=pk)
    category.delete()
    messages.success(request, "Category deleted.")
    return redirect("dashboard_categories")


@staff_required
def dashboard_subcategory_form(request, pk=None):
    subcategory = get_object_or_404(ProductSubCategory, pk=pk) if pk else None
    if request.method == "POST":
        form = ProductSubCategoryForm(request.POST, request.FILES, instance=subcategory)
        if form.is_valid():
            sub = form.save()
            messages.success(request, f"Subcategory '{sub.name}' saved.")
            return redirect("dashboard_categories")
    else:
        form = ProductSubCategoryForm(instance=subcategory)
    return render(
        request,
        "dashboard/categories/subcategory_form.html",
        {"form": form, "subcategory": subcategory, "active_nav": "categories"},
    )


@staff_required
@require_POST
def dashboard_subcategory_delete(request, pk):
    sub = get_object_or_404(ProductSubCategory, pk=pk)
    sub.delete()
    messages.success(request, "Subcategory deleted.")
    return redirect("dashboard_categories")


# ==========================================
# ORDERS & PAYMENTS
# ==========================================

@staff_required
def dashboard_orders(request):
    qs = _placed_orders_qs().select_related("customer").prefetch_related("payments", "items")
    q = request.GET.get("q", "").strip()
    order_status = request.GET.get("order_status", "").strip()
    payment_status = request.GET.get("payment_status", "").strip()

    if q:
        qs = qs.filter(
            Q(order_number__icontains=q)
            | Q(customer__mobile__icontains=q)
            | Q(customer__email__icontains=q)
            | Q(customer__first_name__icontains=q)
            | Q(tracking_number__icontains=q)
        )
    if order_status:
        qs = qs.filter(order_status=order_status)
    if payment_status:
        qs = qs.filter(payment_status=payment_status)

    paginator = Paginator(qs.order_by("-created_at"), 15)
    orders = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "dashboard/orders/list.html",
        {
            "orders": orders,
            "q": q,
            "selected_order_status": order_status,
            "selected_payment_status": payment_status,
            "order_status_choices": Order.ORDER_STATUS_CHOICES,
            "payment_status_choices": Order.PAYMENT_STATUS_CHOICES,
            "active_nav": "orders",
        },
    )


@staff_required
def dashboard_order_detail(request, pk):
    order = get_object_or_404(
        Order.objects.select_related("customer", "coupon").prefetch_related(
            "items",
            "items__product",
            "items__product__variants__variant_images",
            "payments",
            "status_logs",
            "status_logs__changed_by",
        ),
        pk=pk,
    )
    cod_payment = order.payments.filter(payment_method="COD").order_by("-created_at").first()
    is_cod_order = cod_payment is not None or (order.payment_method_label or "").upper() == "CASH ON DELIVERY"
    prev_payment_status = order.payment_status
    prev_order_status = order.order_status

    if request.method == "POST":
        form = OrderUpdateForm(request.POST, instance=order)
        if form.is_valid():
            with transaction.atomic():
                updated = form.save(commit=False)
                txn_id = (form.cleaned_data.get("transaction_id") or "").strip()
                bank_details = (form.cleaned_data.get("bank_details") or "").strip()

                cod_paid_now = is_cod_order and (
                    updated.payment_status == "PAID"
                    or bool(txn_id and txn_id != (cod_payment.transaction_id if cod_payment else ""))
                    or bool(bank_details and bank_details != (cod_payment.bank_details if cod_payment else ""))
                )

                if cod_paid_now and updated.payment_status == "PAID":
                    if prev_payment_status != "PAID" and (
                        updated.order_status == prev_order_status or updated.order_status == "PENDING"
                    ):
                        updated.order_status = "PROCESSING"
                    elif updated.order_status == "PENDING":
                        updated.order_status = "PROCESSING"

                    now_ts = timezone.now()
                    if cod_payment is None:
                        cod_payment = Payment.objects.create(
                            order=updated,
                            payment_method="COD",
                            transaction_id=txn_id or f"COD-PAID-{updated.order_number}",
                            bank_details=bank_details,
                            amount=int((updated.total_amount or Decimal("0.00")) * 100),
                            currency="INR",
                            status="success",
                            order_notes="COD payment received",
                            razorpay_order_id=None,
                            razorpay_payment_id=None,
                        )
                    else:
                        if txn_id:
                            cod_payment.transaction_id = txn_id
                        if bank_details or "bank_details" in request.POST:
                            cod_payment.bank_details = bank_details
                        cod_payment.status = "success"
                        cod_payment.order_notes = "COD payment received"
                        cod_payment.updated_at = now_ts
                        cod_payment.save()

                    updated._status_log_note = (
                        f"COD payment success (Txn: {cod_payment.transaction_id or '-'})"
                    )
                elif cod_payment and (txn_id or bank_details):
                    if txn_id:
                        cod_payment.transaction_id = txn_id
                    cod_payment.bank_details = bank_details
                    cod_payment.updated_at = timezone.now()
                    cod_payment.save()

                updated._status_log_user = request.user
                if not getattr(updated, "_status_log_note", ""):
                    if updated.order_status == "SHIPPED" and (updated.courier_name or updated.tracking_number):
                        updated._status_log_note = " | ".join(
                            p for p in [
                                f"Courier: {updated.courier_name}" if updated.courier_name else "",
                                f"Tracking: {updated.tracking_number}" if updated.tracking_number else "",
                            ] if p
                        )
                    elif updated.notes:
                        updated._status_log_note = updated.notes
                updated.save()

                if updated.payment_status == "PAID" and not is_cod_order:
                    updated.payments.filter(status="UNPAID").update(
                        status="PAID", updated_at=timezone.now()
                    )

                if updated.order_status in ("PROCESSING", "SHIPPED", "DELIVERED") and not updated.stock_deducted:
                    deduct_order_stock(updated)
                elif updated.order_status in ("CANCELLED", "REFUNDED") and updated.stock_deducted:
                    restore_order_stock(updated)

            messages.success(request, f"Order {updated.order_number} updated.")
            return redirect("dashboard_order_detail", pk=order.pk)
        messages.error(request, "Please fix the errors in the order update form.")
    else:
        form = OrderUpdateForm(
            instance=order,
            initial={
                "transaction_id": cod_payment.transaction_id if cod_payment else "",
                "bank_details": cod_payment.bank_details if cod_payment else "",
            },
        )

    return render(
        request,
        "dashboard/orders/detail.html",
        {
            "order": order,
            "form": form,
            "is_cod_order": is_cod_order,
            "cod_payment": cod_payment,
            "active_nav": "orders",
        },
    )


def _get_order_for_document(pk):
    """Fetch an order with related customer, coupon, items, and payments."""
    return get_object_or_404(
        Order.objects.select_related("customer", "coupon").prefetch_related(
            "items", "items__product", "items__product__variants__variant_images", "payments"
        ),
        pk=pk,
    )


@staff_required
def dashboard_order_invoice(request, pk):
    order = _get_order_for_document(pk)
    site_setting = WebsiteSetting.objects.first()
    return render(
        request,
        "dashboard/orders/invoice.html",
        {"order": order, "site_setting": site_setting},
    )


@staff_required
def dashboard_order_invoice_download(request, pk):
    order = _get_order_for_document(pk)
    site_setting = WebsiteSetting.objects.first()
    pdf_bytes = generate_invoice_pdf(order, site_setting)
    response = HttpResponse(pdf_bytes, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="Invoice-{order.order_number}.pdf"'
    return response


@staff_required
def dashboard_order_label(request, pk):
    order = _get_order_for_document(pk)
    site_setting = WebsiteSetting.objects.first()
    barcode_value = (order.tracking_number or order.order_number).upper()
    total_qty = sum((it.quantity or 0) for it in order.items.all())
    is_cod = (order.payment_method_label or "").lower().startswith("cash") and order.payment_status != "PAID"
    return render(
        request,
        "dashboard/orders/label.html",
        {
            "order": order,
            "site_setting": site_setting,
            "barcode_value": barcode_value,
            "barcode_svg": render_code39_svg(barcode_value),
            "total_qty": total_qty,
            "is_cod": is_cod,
        },
    )


@staff_required
def dashboard_order_label_download(request, pk):
    order = _get_order_for_document(pk)
    site_setting = WebsiteSetting.objects.first()
    pdf_bytes = generate_label_pdf(order, site_setting)
    response = HttpResponse(pdf_bytes, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="Label-{order.order_number}.pdf"'
    return response


# ==========================================
# CUSTOMERS
# ==========================================

@staff_required
def dashboard_customers(request):
    qs = Customer.objects.filter(is_superuser=False, is_staff=False).annotate(
        order_count=Count("orders", filter=~Q(orders__order_status="PENDING", orders__payment_status="UNPAID", orders__billing_address="")),
        total_spent=Sum("orders__total_amount", filter=Q(orders__payment_status="PAID")),
    )
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(
            Q(username__icontains=q)
            | Q(email__icontains=q)
            | Q(mobile__icontains=q)
            | Q(first_name__icontains=q)
            | Q(last_name__icontains=q)
        )

    paginator = Paginator(qs.order_by("-date_joined"), 15)
    customers = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "dashboard/customers/list.html",
        {"customers": customers, "q": q, "active_nav": "customers"},
    )


@staff_required
def dashboard_customer_detail(request, pk):
    customer = get_object_or_404(Customer, pk=pk, is_superuser=False)
    orders = (
        Order.objects.filter(customer=customer)
        .exclude(order_status="PENDING", payment_status="UNPAID", billing_address="")
        .prefetch_related("items", "payments")
        .order_by("-created_at")
    )
    addresses = Address.objects.filter(customer=customer)
    return render(
        request,
        "dashboard/customers/detail.html",
        {
            "customer_obj": customer,
            "orders": orders,
            "addresses": addresses,
            "active_nav": "customers",
        },
    )


@staff_required
@require_POST
def dashboard_customer_toggle_active(request, pk):
    customer = get_object_or_404(Customer, pk=pk, is_superuser=False)
    customer.is_active = not customer.is_active
    customer.save(update_fields=["is_active"])
    status_label = "activated" if customer.is_active else "deactivated"
    messages.success(request, f"Customer {customer.mobile} {status_label}.")
    return redirect("dashboard_customers")


# ==========================================
# COUPONS
# ==========================================

@staff_required
def dashboard_coupons(request):
    coupons = Coupon.objects.all().order_by("-created_at")
    return render(
        request,
        "dashboard/coupons/list.html",
        {"coupons": coupons, "active_nav": "coupons"},
    )


@staff_required
def dashboard_coupon_form(request, pk=None):
    coupon = get_object_or_404(Coupon, pk=pk) if pk else None
    if request.method == "POST":
        form = CouponForm(request.POST, instance=coupon)
        if form.is_valid():
            c = form.save()
            messages.success(request, f"Coupon '{c.code}' saved.")
            return redirect("dashboard_coupons")
    else:
        form = CouponForm(instance=coupon)
    return render(
        request,
        "dashboard/coupons/form.html",
        {"form": form, "coupon": coupon, "active_nav": "coupons"},
    )


@staff_required
@require_POST
def dashboard_coupon_delete(request, pk):
    coupon = get_object_or_404(Coupon, pk=pk)
    coupon.delete()
    messages.success(request, "Coupon deleted.")
    return redirect("dashboard_coupons")


# ==========================================
# BANNERS, INFO PAGES & SITE SETTINGS
# ==========================================

@staff_required
def dashboard_settings(request):
    site_setting = WebsiteSetting.objects.first()
    if request.method == "POST":
        form = DashboardSiteSettingForm(request.POST, request.FILES, instance=site_setting)
        if form.is_valid():
            form.save()
            messages.success(request, "Store settings updated successfully.")
            return redirect("dashboard_settings")
    else:
        form = DashboardSiteSettingForm(instance=site_setting)

    banners = Banner.objects.select_related("website_setting").order_by("banner_type", "order", "-created_at")
    pages = InformationPage.objects.all().order_by("sort_order", "title")
    return render(
        request,
        "dashboard/settings/index.html",
        {
            "form": form,
            "site_setting": site_setting,
            "banners": banners,
            "pages": pages,
            "active_nav": "settings",
        },
    )


@staff_required
def dashboard_banner_form(request, pk=None):
    banner = get_object_or_404(Banner, pk=pk) if pk else None
    initial = {}
    if not banner and WebsiteSetting.objects.exists():
        initial["website_setting"] = WebsiteSetting.objects.first()

    if request.method == "POST":
        form = DashboardBannerForm(request.POST, request.FILES, instance=banner)
        if form.is_valid():
            form.save()
            messages.success(request, "Banner saved successfully.")
            return redirect("dashboard_settings")
    else:
        form = DashboardBannerForm(instance=banner, initial=initial)

    return render(
        request,
        "dashboard/settings/banner_form.html",
        {"form": form, "banner": banner, "active_nav": "settings"},
    )


@staff_required
@require_POST
def dashboard_banner_delete(request, pk):
    banner = get_object_or_404(Banner, pk=pk)
    banner.delete()
    messages.success(request, "Banner deleted.")
    return redirect("dashboard_settings")


@staff_required
def dashboard_page_form(request, pk=None):
    page = get_object_or_404(InformationPage, pk=pk) if pk else None
    if request.method == "POST":
        form = DashboardInfoPageForm(request.POST, instance=page)
        if form.is_valid():
            form.save()
            messages.success(request, "Information page saved.")
            return redirect("dashboard_settings")
    else:
        form = DashboardInfoPageForm(instance=page)
    return render(
        request,
        "dashboard/settings/page_form.html",
        {"form": form, "page": page, "active_nav": "settings"},
    )


@staff_required
@require_POST
def dashboard_page_delete(request, pk):
    page = get_object_or_404(InformationPage, pk=pk)
    page.delete()
    messages.success(request, "Page deleted.")
    return redirect("dashboard_settings")


# ==========================================
# REVIEWS, INQUIRIES & NEWSLETTERS
# ==========================================

@staff_required
def dashboard_reviews(request):
    reviews = Review.objects.select_related("product").order_by("-created_at")
    paginator = Paginator(reviews, 20)
    page_obj = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "dashboard/reviews/list.html",
        {"reviews": page_obj, "active_nav": "reviews"},
    )


@staff_required
@require_POST
def dashboard_review_toggle_active(request, pk):
    return _toggle_active_flag(request, Review, pk, "dashboard_reviews", "Review")


@staff_required
@require_POST
def dashboard_review_delete(request, pk):
    review = get_object_or_404(Review, pk=pk)
    review.delete()
    messages.success(request, "Review deleted.")
    return redirect("dashboard_reviews")


@staff_required
def dashboard_inquiries(request):
    inquiries = ContactMessage.objects.all().order_by("is_resolved", "-created_at")
    return render(
        request,
        "dashboard/inquiries/list.html",
        {"inquiries": inquiries, "active_nav": "inquiries"},
    )


@staff_required
@require_POST
def dashboard_inquiry_toggle(request, pk):
    msg_obj = get_object_or_404(ContactMessage, pk=pk)
    msg_obj.is_resolved = not msg_obj.is_resolved
    msg_obj.save(update_fields=["is_resolved"])
    messages.success(request, "Inquiry status updated.")
    return redirect("dashboard_inquiries")


@staff_required
@require_POST
def dashboard_inquiry_delete(request, pk):
    msg_obj = get_object_or_404(ContactMessage, pk=pk)
    msg_obj.delete()
    messages.success(request, "Inquiry deleted.")
    return redirect("dashboard_inquiries")


@staff_required
def dashboard_newsletters(request):
    newsletters = Newsletter.objects.all().order_by("-datetime")
    subscribers = NewsletterSubscriber.objects.all().order_by("-subscribed_at")
    return render(
        request,
        "dashboard/newsletters/list.html",
        {
            "newsletters": newsletters,
            "subscribers": subscribers,
            "active_nav": "newsletters",
        },
    )


@staff_required
def dashboard_newsletter_form(request, pk=None):
    newsletter = get_object_or_404(Newsletter, pk=pk) if pk else None
    if request.method == "POST":
        form = NewsletterForm(request.POST, request.FILES, instance=newsletter)
        if form.is_valid():
            form.save()
            messages.success(request, "Newsletter saved.")
            return redirect("dashboard_newsletters")
    else:
        form = NewsletterForm(instance=newsletter)
    return render(
        request,
        "dashboard/newsletters/form.html",
        {"form": form, "newsletter": newsletter, "active_nav": "newsletters"},
    )


@staff_required
@require_POST
def dashboard_newsletter_delete(request, pk):
    newsletter = get_object_or_404(Newsletter, pk=pk)
    newsletter.delete()
    messages.success(request, "Newsletter deleted.")
    return redirect("dashboard_newsletters")
