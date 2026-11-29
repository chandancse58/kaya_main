from django.urls import path
from . import views

urlpatterns = [
    path("register/", views.register_customer, name="customer_register"),
    path("login/", views.login_view, name="login"),
    path("login/mobile/", views.mobile_otp_login, name="mobile_otp_login"),
    path("logout/", views.logout_view, name="logout"),
    path("profile/", views.customer_profile, name="customer_profile"),
    path("addresses/<int:pk>/delete/", views.delete_customer_address, name="delete_customer_address"),
    path("orders/", views.customer_orders, name="customer_orders"),
    path("orders/<int:order_id>/", views.customer_order_detail, name="customer_order_detail"),
    path("orders/<int:order_id>/invoice/", views.customer_order_invoice_download, name="customer_order_invoice_download"),
    path("api/check-mobile/", views.check_mobile_status, name="check_mobile_status"),
]
