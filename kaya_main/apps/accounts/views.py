import logging
import re
from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login as auth_login, logout as auth_logout
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from dashboard.documents import generate_invoice_pdf
from home.utils import (
    ensure_session_key,
    get_active_cart_order,
    get_current_customer,
    merge_guest_cart_to_customer,
)
from orders.models import Order
from site_settings.models import WebsiteSetting
from wishlist.models import WishlistItem
from .forms import CustomerAddressForm, CustomerProfileForm, CustomerRegistrationForm
from .models import Address
from .sms_service import send_mobile_otp, verify_mobile_otp

Customer = get_user_model()
logger = logging.getLogger(__name__)


def clear_otp_session(request):
    for key in (
        "otp_mobile",
        "otp_email",
        "otp_name",
        "otp_stage",
        "otp_mode",
        "otp_dev_code",
        "otp_terms_accepted",
    ):
        request.session.pop(key, None)


def _sync_customer_session(request, customer, guest_session_key=None):
    auth_login(
        request,
        customer,
        backend="django.contrib.auth.backends.ModelBackend",
    )
    request.session["customer_id"] = customer.pk
    request.session["customer_username"] = customer.username
    request.session["customer_mobile"] = customer.mobile
    request.session["customer_email"] = customer.email
    request.session["customer_first_name"] = customer.first_name or customer.username
    if guest_session_key:
        request.session["customer_session_key"] = guest_session_key
    request.session.set_expiry(60 * 60 * 24 * 14)

    if guest_session_key:
        merge_guest_cart_to_customer(guest_session_key, customer)
        existing_product_ids = WishlistItem.objects.filter(customer=customer).values_list("product_id", flat=True)
        WishlistItem.objects.filter(
            session_key=guest_session_key, customer__isnull=True
        ).exclude(product_id__in=existing_product_ids).update(customer=customer)
        WishlistItem.objects.filter(
            session_key=guest_session_key, customer__isnull=True
        ).delete()


def _safe_next_url(request, fallback="home"):
    next_url = request.GET.get("next") or request.POST.get("next") or request.session.pop("checkout_next_url", None) or request.session.pop("next_url", None)
    if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        return next_url
    return fallback


@require_GET
def check_mobile_status(request):
    mobile = request.GET.get("mobile", "").strip()
    if not re.fullmatch(r"[6-9]\d{9}", mobile):
        return JsonResponse({"valid": False, "exists": False})
    customer = Customer.objects.filter(mobile=mobile).first()
    return JsonResponse({
        "valid": True,
        "exists": bool(customer),
        "restricted": bool(customer and (not customer.is_active or customer.is_superuser)),
    })


@require_http_methods(["GET", "POST"])
def mobile_otp_login(request):
    next_param = request.GET.get("next") or request.POST.get("next")
    if next_param and url_has_allowed_host_and_scheme(next_param, allowed_hosts={request.get_host()}):
        request.session["checkout_next_url"] = next_param

    if get_current_customer(request) and request.method == "GET":
        return redirect("customer_profile")

    if request.method == "POST":
        action = request.POST.get("action", "")

        if action == "send_otp":
            raw_mobile = request.POST.get("mobile", "").strip()
            digits_only = re.sub(r"\D", "", raw_mobile)
            mobile = digits_only[-10:] if len(digits_only) >= 10 else digits_only
            email = request.POST.get("email", "").strip().lower()
            full_name = request.POST.get("full_name", "").strip()
            accepted_terms = request.POST.get("terms") == "on"

            if not re.fullmatch(r"[6-9]\d{9}", mobile):
                messages.error(request, "Enter a valid 10-digit Indian mobile number.")
                return redirect("mobile_otp_login")

            if not accepted_terms:
                messages.error(request, "Please accept the Terms of Use and Privacy Policy.")
                return redirect("mobile_otp_login")

            customer = Customer.objects.filter(mobile=mobile).first()
            if customer and (not customer.is_active or customer.is_superuser):
                messages.error(request, "This account cannot sign in using customer OTP login.")
                return redirect("mobile_otp_login")

            if customer is None:
                if not email:
                    messages.error(request, "Email address is required for new customer registration.")
                    return redirect("mobile_otp_login")
                try:
                    validate_email(email)
                except ValidationError:
                    messages.error(request, "Please enter a valid email address.")
                    return redirect("mobile_otp_login")

            ok, mode, detail = send_mobile_otp(mobile)
            if not ok:
                messages.error(request, detail or "Could not send OTP. Please try again.")
                return redirect("mobile_otp_login")

            request.session["otp_mobile"] = mobile
            request.session["otp_email"] = email
            request.session["otp_name"] = full_name
            request.session["otp_stage"] = "verify"
            request.session["otp_mode"] = mode
            request.session["otp_terms_accepted"] = True
            if mode == "local" and detail:
                request.session["otp_dev_code"] = detail
            else:
                request.session.pop("otp_dev_code", None)
            request.session.set_expiry(300)

            messages.success(request, f"A 6-digit OTP has been sent to +91 {mobile}.")
            return redirect("mobile_otp_login")

        elif action == "verify_otp":
            mobile = request.session.get("otp_mobile")
            email = request.session.get("otp_email", "")
            full_name = request.session.get("otp_name", "")
            otp_mode = request.session.get("otp_mode", "twilio")
            otp = request.POST.get("otp", "").strip()
            if not otp:
                otp = "".join(request.POST.get(f"otp_d{i}", "").strip() for i in range(1, 7))

            if (
                not mobile
                or request.session.get("otp_stage") != "verify"
                or not request.session.get("otp_terms_accepted")
            ):
                clear_otp_session(request)
                messages.error(request, "Your verification session expired. Please start again.")
                return redirect("mobile_otp_login")

            if not re.fullmatch(r"\d{6}", otp):
                messages.error(request, "Please enter all 6 digits of your OTP.")
                return redirect("mobile_otp_login")

            approved, err_msg = verify_mobile_otp(mobile, otp, mode=otp_mode)
            if not approved:
                messages.error(request, err_msg or "Incorrect or expired OTP.")
                return redirect("mobile_otp_login")

            guest_session_key = ensure_session_key(request)

            try:
                with transaction.atomic():
                    customer = Customer.objects.select_for_update().filter(mobile=mobile).first()
                    if customer is None:
                        if not email:
                            messages.error(request, "Email address is required to create your customer account.")
                            clear_otp_session(request)
                            return redirect("mobile_otp_login")

                        username = email
                        if Customer.objects.filter(username=username).exists():
                            username = f"user_{mobile}"

                        parts = full_name.split(None, 1) if full_name else []
                        customer = Customer.objects.create(
                            username=username,
                            mobile=mobile,
                            email=email,
                            first_name=parts[0] if parts else "",
                            last_name=parts[1] if len(parts) > 1 else "",
                            is_active=True,
                        )
                        customer.set_unusable_password()
                        customer.save(update_fields=["password"])

                    if not customer.is_active or customer.is_superuser:
                        messages.error(request, "This account cannot sign in using mobile OTP.")
                        return redirect("mobile_otp_login")

            except IntegrityError:
                logger.exception("Customer creation failed after OTP verification.")
                customer = Customer.objects.filter(mobile=mobile).first()
                if customer is None or not customer.is_active or customer.is_superuser:
                    messages.error(request, "Unable to complete sign in. Please try again.")
                    return redirect("mobile_otp_login")

            clear_otp_session(request)
            _sync_customer_session(request, customer, guest_session_key=guest_session_key)

            messages.success(request, "Mobile verified successfully. Welcome to Kaya Fashion!")
            active_order = get_active_cart_order(request, prefetch=False)
            default_redirect = "checkout" if (active_order and active_order.items.exists()) else "customer_profile"
            target = _safe_next_url(request, fallback=default_redirect)
            return redirect(target)

        elif action == "resend_otp":
            mobile = request.session.get("otp_mobile")
            if not mobile or request.session.get("otp_stage") != "verify":
                clear_otp_session(request)
                messages.error(request, "Please enter your mobile number again.")
                return redirect("mobile_otp_login")

            ok, mode, detail = send_mobile_otp(mobile)
            if not ok:
                messages.error(request, detail or "Could not resend OTP right now.")
                return redirect("mobile_otp_login")

            request.session["otp_mode"] = mode
            if mode == "local" and detail:
                request.session["otp_dev_code"] = detail
            request.session.set_expiry(300)
            messages.success(request, f"A new OTP has been sent to +91 {mobile}.")
            return redirect("mobile_otp_login")

        elif action == "change_mobile":
            clear_otp_session(request)
            return redirect("mobile_otp_login")

    context = {
        "otp_stage": request.session.get("otp_stage", "mobile"),
        "otp_mobile": request.session.get("otp_mobile", ""),
        "otp_dev_code": request.session.get("otp_dev_code", ""),
    }
    return render(request, "accounts/mobile_otp_login.html", context)


@require_http_methods(["GET", "POST"])
def login_view(request):
    if get_current_customer(request):
        return redirect("customer_profile")

    if request.method == "POST":
        identifier = request.POST.get("identifier", "").strip()
        password = request.POST.get("password", "")
        guest_session_key = ensure_session_key(request)

        user_obj = Customer.objects.filter(
            Q(username__iexact=identifier)
            | Q(email__iexact=identifier)
            | Q(mobile=identifier)
        ).first()

        user = None
        if user_obj:
            user = authenticate(request, username=user_obj.username, password=password)

        if user and user.is_active:
            if user.is_staff or user.is_superuser:
                auth_login(request, user)
                messages.success(request, f"Welcome back, {user.username}!")
                return redirect("dashboard_home")
            _sync_customer_session(request, user, guest_session_key=guest_session_key)
            messages.success(request, f"Welcome back, {user.first_name or user.username}!")
            return redirect(_safe_next_url(request, fallback="home"))

        messages.error(request, "Invalid credentials. You can also sign in instantly using Mobile OTP.")

    return render(request, "accounts/login.html")


@require_http_methods(["GET", "POST"])
def register_customer(request):
    if get_current_customer(request):
        return redirect("customer_profile")

    if request.method == "POST":
        form = CustomerRegistrationForm(request.POST)
        if form.is_valid():
            guest_session_key = ensure_session_key(request)
            customer = form.save()
            _sync_customer_session(request, customer, guest_session_key=guest_session_key)
            messages.success(request, f"Account created successfully! Welcome, {customer.first_name or customer.username}.")
            return redirect("home")
    else:
        form = CustomerRegistrationForm()

    return render(request, "accounts/register.html", {"form": form})


@require_http_methods(["GET", "POST"])
def logout_view(request):
    for key in (
        "customer_id",
        "customer_username",
        "customer_mobile",
        "customer_email",
        "customer_first_name",
        "customer_session_key",
    ):
        request.session.pop(key, None)
    clear_otp_session(request)
    auth_logout(request)
    messages.success(request, "You have been logged out successfully.")
    return redirect("home")


@require_http_methods(["GET", "POST"])
def customer_profile(request):
    customer = get_current_customer(request)
    if not customer:
        request.session["checkout_next_url"] = request.get_full_path()
        messages.info(request, "Please sign in with your mobile number to view your profile.")
        return redirect("mobile_otp_login")

    profile_form = CustomerProfileForm(instance=customer)
    address_form = CustomerAddressForm()

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "update_profile":
            profile_form = CustomerProfileForm(request.POST, instance=customer)
            if profile_form.is_valid():
                profile_form.save()
                request.session["customer_email"] = customer.email
                request.session["customer_first_name"] = customer.first_name or customer.username
                messages.success(request, "Profile updated successfully.")
                return redirect("customer_profile")
        elif action == "add_address":
            address_form = CustomerAddressForm(request.POST)
            if address_form.is_valid():
                addr = address_form.save(commit=False)
                addr.customer = customer
                addr.save()
                messages.success(request, "Address added successfully.")
                return redirect("customer_profile")

    addresses = Address.objects.filter(customer=customer).order_by("-is_default", "-id")
    recent_orders = (
        Order.objects.filter(customer=customer)
        .exclude(order_status="PENDING", payment_status="UNPAID", billing_address="")
        .prefetch_related("items", "payments")
        .order_by("-created_at")[:10]
    )

    return render(
        request,
        "accounts/profile.html",
        {
            "customer": customer,
            "profile_form": profile_form,
            "address_form": address_form,
            "addresses": addresses,
            "recent_orders": recent_orders,
        },
    )


@require_POST
def delete_customer_address(request, pk):
    customer = get_current_customer(request)
    if not customer:
        return redirect("mobile_otp_login")
    address = get_object_or_404(Address, pk=pk, customer=customer)
    address.delete()
    messages.success(request, "Address removed.")
    return redirect("customer_profile")


def customer_orders(request):
    customer = get_current_customer(request)
    if not customer:
        request.session["checkout_next_url"] = request.get_full_path()
        return redirect("mobile_otp_login")

    orders = (
        Order.objects.filter(customer=customer)
        .exclude(order_status="PENDING", payment_status="UNPAID", billing_address="")
        .prefetch_related("items", "payments")
        .order_by("-created_at")
    )
    return render(request, "accounts/orders.html", {"orders": orders, "customer": customer})


def customer_order_detail(request, order_id):
    customer = get_current_customer(request)
    if not customer:
        request.session["checkout_next_url"] = request.get_full_path()
        return redirect("mobile_otp_login")

    order = get_object_or_404(
        Order.objects.prefetch_related(
            "items",
            "items__product",
            "items__product__variants__variant_images",
            "payments",
            "status_logs",
        ),
        pk=order_id,
        customer=customer,
    )
    return render(request, "accounts/order_detail.html", {"order": order, "customer": customer})


def customer_order_invoice_download(request, order_id):
    customer = get_current_customer(request)
    if not customer:
        request.session["checkout_next_url"] = request.get_full_path()
        return redirect("mobile_otp_login")

    order = get_object_or_404(
        Order.objects.select_related("customer", "coupon")
        .prefetch_related("items", "payments")
        .exclude(order_status="PENDING", payment_status="UNPAID", billing_address=""),
        pk=order_id,
        customer=customer,
    )
    site_setting = WebsiteSetting.objects.first()
    pdf_bytes = generate_invoice_pdf(order, site_setting)
    response = HttpResponse(pdf_bytes, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="Invoice-{order.order_number}.pdf"'
    return response
