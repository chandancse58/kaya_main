import logging
import uuid
from decimal import Decimal, ROUND_HALF_UP

import razorpay
from django.conf import settings
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.db import transaction
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.models import Address
from home.utils import (
    deduct_order_stock,
    ensure_session_key,
    get_active_cart_order,
    get_current_customer,
    prune_inactive_cart_items,
    recalculate_order_totals,
)
from products.models import CustomerAddresses
from .forms import ApplyCouponForm, CouponForm
from .models import Coupon, Order, Payment

logger = logging.getLogger(__name__)


def get_razorpay_client():
    return razorpay.Client(
        auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET)
    )


def get_amount_in_paise(amount):
    return int(
        (Decimal(str(amount)) * Decimal("100")).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )


def _increment_coupon_usage(order):
    if order.coupon_id:
        Coupon.objects.filter(pk=order.coupon_id).update(
            used_count=order.coupon.used_count + 1
        )


@require_POST
def apply_coupon(request):
    order = get_active_cart_order(request, prefetch=False)
    if not order:
        messages.error(request, "Your cart is empty.")
        return redirect("cart_view")

    form = ApplyCouponForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Please enter a valid coupon code.")
        return redirect("checkout")

    code = form.cleaned_data["code"].strip().upper()
    coupon = Coupon.objects.filter(code__iexact=code).first()
    if not coupon:
        messages.error(request, f"Coupon '{code}' does not exist.")
        return redirect("checkout")

    recalculate_order_totals(order)
    is_valid, msg = coupon.is_valid(cart_total=order.subtotal)
    if not is_valid:
        messages.error(request, msg)
        return redirect("checkout")

    order.coupon = coupon
    recalculate_order_totals(order)
    messages.success(
        request,
        f"Coupon {coupon.code} applied! You saved ₹{order.discount_amount:.2f}.",
    )
    return redirect("checkout")


@require_POST
def remove_coupon(request):
    order = get_active_cart_order(request, prefetch=False)
    if order and order.coupon_id:
        order.coupon = None
        recalculate_order_totals(order)
        messages.info(request, "Coupon removed.")
    return redirect("checkout")


@require_POST
def create_razorpay_order(request):
    """Create a Razorpay order using the server-calculated cart total."""
    order = get_active_cart_order(request, prefetch=True)
    if not order or not getattr(order, "prefetched_items", None):
        return JsonResponse({"error": "Your shopping cart is empty."}, status=400)

    recalculate_order_totals(order)
    if order.total_amount <= Decimal("0.00"):
        return JsonResponse({"error": "Invalid order amount."}, status=400)

    amount_paise = get_amount_in_paise(order.total_amount)
    if amount_paise < 100:
        return JsonResponse({"error": "Minimum payment amount is ₹1."}, status=400)

    try:
        client = get_razorpay_client()
        razorpay_order = client.order.create(
            data={
                "amount": amount_paise,
                "currency": "INR",
                "receipt": order.order_number,
            }
        )
    except Exception:
        logger.exception("Failed to create Razorpay order")
        return JsonResponse(
            {"error": "Unable to initiate payment. Please try again."}, status=502
        )

    if razorpay_order.get("status") != "created":
        return JsonResponse(
            {"error": "Order creation failed. Please try again."}, status=500
        )

    order.razorpay_order_id = razorpay_order["id"]
    order.save(update_fields=["razorpay_order_id", "updated_at"])

    request.session["current_order_id"] = order.pk
    request.session["razorpay_order_id"] = razorpay_order["id"]
    request.session["razorpay_amount"] = amount_paise

    return JsonResponse({
        "key": settings.RAZORPAY_KEY_ID,
        "order_id": razorpay_order["id"],
        "amount": amount_paise,
        "currency": "INR",
        "name": "Kaya Fashion",
    })


@require_POST
def redirect_to_razorpay(request):
    session_key = ensure_session_key(request)
    customer = get_current_customer(request)

    if not customer:
        request.session["checkout_next_url"] = request.get_full_path()
        messages.error(request, "Please sign in to complete your order.")
        return redirect("mobile_otp_login")

    order = get_active_cart_order(request, prefetch=False)
    if order:
        removed = prune_inactive_cart_items(order)
        if removed:
            messages.warning(request, f"Unavailable item(s) removed from your cart: {', '.join(removed)}.")
    if not order or not order.items.exists():
        messages.error(request, "Your cart is empty. Please add products.")
        return redirect("cart_view")

    recalculate_order_totals(order)
    request.session["current_order_id"] = order.pk
    request.session.modified = True

    billing = {
        "full_name": request.POST.get("full_name", "").strip(),
        "phone": customer.mobile or request.POST.get("phone", "").strip(),
        "email": customer.email or request.POST.get("email", "").strip(),
        "address": request.POST.get("address", "").strip(),
        "city": request.POST.get("city", "").strip(),
        "state": request.POST.get("state", "").strip(),
        "pincode": request.POST.get("pincode", "").strip(),
    }

    if not all([
        billing["full_name"],
        billing["phone"],
        billing["address"],
        billing["city"],
        billing["state"],
        billing["pincode"],
    ]):
        messages.error(request, "Please complete all required billing address fields.")
        return redirect("checkout")

    different_shipping = request.POST.get("different_shipping") == "on"
    if different_shipping:
        shipping = {
            "full_name": request.POST.get("shipping_full_name", "").strip(),
            "phone": request.POST.get("shipping_phone", "").strip(),
            "email": request.POST.get("shipping_email", "").strip() or billing["email"],
            "address": request.POST.get("shipping_address", "").strip(),
            "city": request.POST.get("shipping_city", "").strip(),
            "state": request.POST.get("shipping_state", "").strip(),
            "pincode": request.POST.get("shipping_pincode", "").strip(),
        }
        if not all([
            shipping["full_name"],
            shipping["phone"],
            shipping["address"],
            shipping["city"],
            shipping["state"],
            shipping["pincode"],
        ]):
            messages.error(request, "Please complete all shipping address fields.")
            return redirect("checkout")
    else:
        shipping = billing.copy()

    payment_method = request.POST.get("payment_method", "RAZORPAY").strip().upper()
    if payment_method not in ("RAZORPAY", "COD"):
        messages.error(request, "Invalid payment method selected.")
        return redirect("checkout")

    billing_address = (
        f"{billing['full_name']}\n"
        f"Phone: {billing['phone']}\n"
        f"Email: {billing['email']}\n"
        f"{billing['address']}\n"
        f"{billing['city']}, {billing['state']} - {billing['pincode']}\n"
        f"India"
    )
    shipping_address = (
        f"{shipping['full_name']}\n"
        f"Phone: {shipping['phone']}\n"
        f"Email: {shipping['email']}\n"
        f"{shipping['address']}\n"
        f"{shipping['city']}, {shipping['state']} - {shipping['pincode']}\n"
        f"India"
    )
    order_notes = request.POST.get("order_notes", "").strip()

    with transaction.atomic():
        locked_order = Order.objects.select_for_update().get(pk=order.pk)

        # Sync customer profile name if missing
        if not customer.first_name and billing["full_name"]:
            parts = billing["full_name"].split(None, 1)
            customer.first_name = parts[0]
            customer.last_name = parts[1] if len(parts) > 1 else ""
            customer.save(update_fields=["first_name", "last_name"])
            request.session["customer_first_name"] = customer.first_name

        # Map/update Address (customer_addresses)
        existing_addr = Address.objects.filter(
            customer=customer,
            address_line__iexact=billing["address"],
            pincode=billing["pincode"],
        ).first()
        if existing_addr:
            existing_addr.city = billing["city"]
            existing_addr.state = billing["state"]
            existing_addr.is_default = True
            existing_addr.save()
        else:
            Address.objects.create(
                customer=customer,
                address_line=billing["address"],
                city=billing["city"],
                state=billing["state"],
                pincode=billing["pincode"],
                is_default=True,
            )

        # Map/update CustomerAddresses (products_customeraddresses)
        try:
            existing_caddr = CustomerAddresses.objects.filter(
                customer_id=customer.pk,
                address__iexact=billing["address"],
                pincode=billing["pincode"],
                address_type="BILLING",
            ).first()
            if existing_caddr:
                existing_caddr.full_name = billing["full_name"]
                existing_caddr.phone = billing["phone"]
                existing_caddr.email = billing["email"]
                existing_caddr.city = billing["city"]
                existing_caddr.state = billing["state"]
                existing_caddr.is_default = True
                existing_caddr.save()
            else:
                CustomerAddresses.objects.filter(
                    customer_id=customer.pk, address_type="BILLING", is_default=True
                ).update(is_default=False)
                CustomerAddresses.objects.create(
                    customer_id=customer.pk,
                    full_name=billing["full_name"],
                    phone=billing["phone"],
                    email=billing["email"],
                    address=billing["address"],
                    city=billing["city"],
                    state=billing["state"],
                    pincode=billing["pincode"],
                    country="India",
                    address_type="BILLING",
                    is_default=True,
                )
            if different_shipping:
                CustomerAddresses.objects.create(
                    customer_id=customer.pk,
                    full_name=shipping["full_name"],
                    phone=shipping["phone"],
                    email=shipping["email"],
                    address=shipping["address"],
                    city=shipping["city"],
                    state=shipping["state"],
                    pincode=shipping["pincode"],
                    country="India",
                    address_type="SHIPPING",
                )
        except Exception:
            logger.debug("Skipped legacy CustomerAddresses snapshot", exc_info=True)

        locked_order.billing_address = billing_address
        locked_order.shipping_address = shipping_address
        locked_order.notes = order_notes
        locked_order.save()

        amount_paise = get_amount_in_paise(locked_order.total_amount)

        if payment_method == "COD":
            locked_order.payment_status = "UNPAID"
            locked_order.order_status = "PROCESSING"
            locked_order._status_log_note = "Cash on Delivery order confirmed"
            locked_order._status_log_user = customer
            locked_order.save(update_fields=["payment_status", "order_status", "updated_at"])

            Payment.objects.create(
                order=locked_order,
                payment_method="COD",
                transaction_id=f"COD-{locked_order.order_number}",
                amount=amount_paise,
                currency="INR",
                status="UNPAID",
                order_notes="Cash on Delivery",
                raw_response={
                    "payment_method": "COD",
                    "amount": amount_paise,
                    "currency": "INR",
                    "status": "pending",
                },
                razorpay_order_id=None,
                razorpay_payment_id=None,
            )
            _increment_coupon_usage(locked_order)
            deduct_order_stock(locked_order)
            request.session.pop("current_order_id", None)
            request.session["last_successful_order_id"] = locked_order.pk
            messages.success(request, "Your Cash on Delivery order has been placed successfully!")
            return redirect("order_confirmation", id=locked_order.pk)

        # Online payment via Razorpay
        if not settings.RAZORPAY_KEY_ID or not settings.RAZORPAY_KEY_SECRET:
            messages.error(request, "Online payment gateway is not configured.")
            return redirect("checkout")

        if locked_order.total_amount <= Decimal("0.00") or amount_paise < 100:
            messages.error(request, "Invalid order amount. Please review your cart.")
            return redirect("checkout")

        try:
            client = get_razorpay_client()
            razorpay_order = client.order.create({
                "amount": amount_paise,
                "currency": "INR",
                "receipt": f"KAYA-{locked_order.pk}",
                "notes": {
                    "order_id": str(locked_order.pk),
                    "order_number": locked_order.order_number,
                    "customer": billing["full_name"],
                    "phone": billing["phone"],
                },
            })
        except Exception:
            logger.exception("Razorpay order creation failed for Order ID %s", locked_order.pk)
            messages.error(request, "Unable to connect to Razorpay. Please try again or use Cash on Delivery.")
            return redirect("checkout")

        locked_order.razorpay_order_id = razorpay_order["id"]
        locked_order.save(update_fields=["razorpay_order_id", "updated_at"])

        request.session["razorpay_order_id"] = razorpay_order["id"]
        request.session["razorpay_amount"] = amount_paise
        request.session["current_order_id"] = locked_order.pk

    return render(
        request,
        "payment/razorpay.html",
        {
            "order": locked_order,
            "razorpay_order": razorpay_order,
            "razorpay_key": settings.RAZORPAY_KEY_ID,
            "customer_name": billing["full_name"],
            "customer_email": billing["email"],
            "customer_phone": billing["phone"],
        },
    )


def _complete_razorpay_verification(request):
    local_order_id = request.session.get("current_order_id")
    razorpay_order_id = request.POST.get("razorpay_order_id", "").strip()
    razorpay_payment_id = request.POST.get("razorpay_payment_id", "").strip()
    razorpay_signature = request.POST.get("razorpay_signature", "").strip()

    if not all([local_order_id, razorpay_order_id, razorpay_payment_id, razorpay_signature]):
        messages.error(request, "Missing payment verification details.")
        return redirect("payment_failure")

    customer = get_current_customer(request)
    order_qs = Order.objects.filter(pk=local_order_id)
    if customer:
        order_qs = order_qs.filter(customer=customer)
    else:
        order_qs = order_qs.filter(session_key=request.session.session_key, customer__isnull=True)

    order = order_qs.first()
    if not order:
        messages.error(request, "Order not found or session expired.")
        return redirect("payment_failure")

    if order.payment_status == "PAID":
        return redirect("order_confirmation", id=order.pk)

    if order.razorpay_order_id != razorpay_order_id:
        messages.error(request, "Payment order mismatch.")
        return redirect("payment_failure")

    try:
        client = get_razorpay_client()
        client.utility.verify_payment_signature({
            "razorpay_order_id": razorpay_order_id,
            "razorpay_payment_id": razorpay_payment_id,
            "razorpay_signature": razorpay_signature,
        })
        payment_data = client.payment.fetch(razorpay_payment_id)

        expected_paise = get_amount_in_paise(order.total_amount)
        if payment_data.get("order_id") != razorpay_order_id:
            raise ValueError("Payment order mismatch.")
        if int(payment_data.get("amount", 0)) != expected_paise:
            raise ValueError("Payment amount mismatch.")
        if payment_data.get("currency") != "INR":
            raise ValueError("Payment currency mismatch.")
        if payment_data.get("status") != "captured":
            messages.warning(request, "Payment has not been captured yet.")
            return redirect("payment_failure")

        with transaction.atomic():
            locked_order = Order.objects.select_for_update().get(pk=order.pk)
            Payment.objects.update_or_create(
                razorpay_order_id=razorpay_order_id,
                defaults={
                    "order": locked_order,
                    "payment_method": "RAZORPAY",
                    "razorpay_payment_id": razorpay_payment_id,
                    "transaction_id": razorpay_payment_id,
                    "amount": expected_paise,
                    "currency": "INR",
                    "status": "CAPTURED",
                    "raw_response": dict(payment_data),
                    "order_notes": "Prepaid payment via Razorpay",
                },
            )
            if locked_order.payment_status != "PAID":
                locked_order.payment_status = "PAID"
                locked_order.order_status = "PROCESSING"
                locked_order.razorpay_payment_id = razorpay_payment_id
                locked_order._status_log_note = f"Online payment captured ({razorpay_payment_id})"
                locked_order._status_log_user = customer
                locked_order.save(update_fields=[
                    "payment_status", "order_status", "razorpay_payment_id", "updated_at"
                ])
                _increment_coupon_usage(locked_order)
                deduct_order_stock(locked_order)

    except Exception:
        logger.exception("Razorpay verification failed for Order ID %s", order.pk)
        messages.error(request, "Payment verification failed. Please contact support if any amount was deducted.")
        return redirect("payment_failure")

    request.session["last_successful_payment_id"] = razorpay_payment_id
    request.session["last_successful_order_id"] = order.pk
    request.session.pop("razorpay_order_id", None)
    request.session.pop("razorpay_amount", None)
    request.session.pop("current_order_id", None)

    messages.success(request, "Payment successful! Your order has been confirmed.")
    return redirect("order_confirmation", id=order.pk)


@require_POST
def razorpay_payment_return(request):
    return _complete_razorpay_verification(request)


@require_POST
def verify_razorpay_payment(request):
    return _complete_razorpay_verification(request)


def payment_success(request):
    order_id = request.session.get("last_successful_order_id")
    if order_id:
        return redirect("order_confirmation", id=order_id)
    return render(request, "payment/payment_success.html")


def payment_failure(request):
    order_id = request.session.get("current_order_id")
    customer = get_current_customer(request)

    order = None
    if order_id:
        if customer:
            order = Order.objects.filter(pk=order_id, customer=customer).first()
        elif request.session.session_key:
            order = Order.objects.filter(
                pk=order_id, session_key=request.session.session_key, customer__isnull=True
            ).first()

    if order and order.payment_status == "PAID":
        return redirect("order_confirmation", id=order.pk)

    return render(request, "payment/payment_failed.html", {"order": order})


def order_confirmation(request, id):
    order = get_object_or_404(
        Order.objects.prefetch_related(
            "payments", "items", "items__product", "items__product__variants__variant_images"
        ),
        id=id,
    )
    customer = get_current_customer(request)

    if customer:
        if order.customer_id != customer.pk:
            return HttpResponseForbidden("You cannot view this order.")
    else:
        if order.customer_id is not None or order.session_key != request.session.session_key:
            return HttpResponseForbidden("You cannot view this order.")

    is_cod = order.payments.filter(payment_method="COD").exists()
    if order.payment_status != "PAID" and not is_cod:
        messages.warning(request, "Payment is not yet confirmed for this order.")
        return redirect("payment_failure")

    context = {
        "order": order,
        "order_items": order.items.all(),
        "is_cod": is_cod,
    }
    return render(request, "orders/order_confirmation.html", context)


# ==========================================
# STAFF COUPON CRUD
# ==========================================

@staff_member_required
def coupon_list(request):
    coupons = Coupon.objects.all()
    return render(request, "orders/coupon_list.html", {"coupons": coupons})


@staff_member_required
def coupon_create(request):
    if request.method == "POST":
        form = CouponForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Coupon created successfully.")
            return redirect("dashboard_coupons")
    else:
        form = CouponForm()
    return render(request, "orders/coupon_form.html", {"form": form, "title": "Create Coupon"})


@staff_member_required
def coupon_update(request, pk):
    coupon = get_object_or_404(Coupon, pk=pk)
    if request.method == "POST":
        form = CouponForm(request.POST, instance=coupon)
        if form.is_valid():
            form.save()
            messages.success(request, "Coupon updated successfully.")
            return redirect("dashboard_coupons")
    else:
        form = CouponForm(instance=coupon)
    return render(request, "orders/coupon_form.html", {"form": form, "title": "Edit Coupon"})


@staff_member_required
def coupon_delete(request, pk):
    coupon = get_object_or_404(Coupon, pk=pk)
    if request.method == "POST":
        coupon.delete()
        messages.success(request, "Coupon deleted successfully.")
        return redirect("dashboard_coupons")
    return render(request, "orders/coupon_confirm_delete.html", {"coupon": coupon})
