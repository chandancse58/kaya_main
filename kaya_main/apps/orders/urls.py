from django.urls import path
from . import views

urlpatterns = [
    # Coupon Management (Staff)
    path("coupons/", views.coupon_list, name="coupon_list"),
    path("coupons/create/", views.coupon_create, name="coupon_create"),
    path("coupons/edit/<int:pk>/", views.coupon_update, name="coupon_update"),
    path("coupons/delete/<int:pk>/", views.coupon_delete, name="coupon_delete"),

    # Public Coupon Apply/Remove
    path("coupon/apply/", views.apply_coupon, name="apply_coupon"),
    path("coupon/remove/", views.remove_coupon, name="remove_coupon"),

    # Checkout & Payment Flows
    path("create-razorpay-order/", views.create_razorpay_order, name="create_razorpay_order"),
    path("redirect-to-razorpay/", views.redirect_to_razorpay, name="redirect_to_razorpay"),
    path("razorpay-payment-return/", views.razorpay_payment_return, name="razorpay_payment_return"),
    path("payment/verify/", views.verify_razorpay_payment, name="verify_razorpay_payment"),
    path("payment/success/", views.payment_success, name="payment_success"),
    path("payment/failure/", views.payment_failure, name="payment_failure"),
    path("order-confirmation/<int:id>/", views.order_confirmation, name="order_confirmation"),
]
