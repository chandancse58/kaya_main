from django.urls import path
from . import views

urlpatterns = [
    path("login/", views.dashboard_login, name="dashboard_login"),
    path("logout/", views.dashboard_logout, name="dashboard_logout"),
    path("", views.dashboard_home, name="dashboard_home"),

    # Products
    path("products/", views.dashboard_products, name="dashboard_products"),
    path("products/add/", views.dashboard_product_form, name="dashboard_product_add"),
    path("products/<int:pk>/edit/", views.dashboard_product_form, name="dashboard_product_edit"),
    path("products/<int:pk>/toggle/", views.dashboard_product_toggle_active, name="dashboard_product_toggle"),
    path("products/<int:pk>/delete/", views.dashboard_product_delete, name="dashboard_product_delete"),
    path("products/image/<int:image_id>/delete/", views.dashboard_product_image_delete, name="dashboard_product_image_delete"),

    # Categories & Subcategories
    path("categories/", views.dashboard_categories, name="dashboard_categories"),
    path("categories/add/", views.dashboard_category_form, name="dashboard_category_add"),
    path("categories/<int:pk>/edit/", views.dashboard_category_form, name="dashboard_category_edit"),
    path("categories/<int:pk>/toggle/", views.dashboard_category_toggle_active, name="dashboard_category_toggle"),
    path("categories/<int:pk>/delete/", views.dashboard_category_delete, name="dashboard_category_delete"),
    path("subcategories/add/", views.dashboard_subcategory_form, name="dashboard_subcategory_add"),
    path("subcategories/<int:pk>/edit/", views.dashboard_subcategory_form, name="dashboard_subcategory_edit"),
    path("subcategories/<int:pk>/toggle/", views.dashboard_subcategory_toggle_active, name="dashboard_subcategory_toggle"),
    path("subcategories/<int:pk>/delete/", views.dashboard_subcategory_delete, name="dashboard_subcategory_delete"),

    # Orders, Invoices & Shipping Labels
    path("orders/", views.dashboard_orders, name="dashboard_orders"),
    path("orders/<int:pk>/", views.dashboard_order_detail, name="dashboard_order_detail"),
    path("orders/<int:pk>/invoice/", views.dashboard_order_invoice, name="dashboard_order_invoice"),
    path("orders/<int:pk>/invoice/download/", views.dashboard_order_invoice_download, name="dashboard_order_invoice_download"),
    path("orders/<int:pk>/label/", views.dashboard_order_label, name="dashboard_order_label"),
    path("orders/<int:pk>/label/download/", views.dashboard_order_label_download, name="dashboard_order_label_download"),

    # Customers
    path("customers/", views.dashboard_customers, name="dashboard_customers"),
    path("customers/<int:pk>/", views.dashboard_customer_detail, name="dashboard_customer_detail"),
    path("customers/<int:pk>/toggle/", views.dashboard_customer_toggle_active, name="dashboard_customer_toggle"),

    # Coupons
    path("coupons/", views.dashboard_coupons, name="dashboard_coupons"),
    path("coupons/add/", views.dashboard_coupon_form, name="dashboard_coupon_add"),
    path("coupons/<int:pk>/edit/", views.dashboard_coupon_form, name="dashboard_coupon_edit"),
    path("coupons/<int:pk>/delete/", views.dashboard_coupon_delete, name="dashboard_coupon_delete"),

    # Settings, Banners, Pages
    path("settings/", views.dashboard_settings, name="dashboard_settings"),
    path("banners/add/", views.dashboard_banner_form, name="dashboard_banner_add"),
    path("banners/<int:pk>/edit/", views.dashboard_banner_form, name="dashboard_banner_edit"),
    path("banners/<int:pk>/delete/", views.dashboard_banner_delete, name="dashboard_banner_delete"),
    path("pages/add/", views.dashboard_page_form, name="dashboard_page_add"),
    path("pages/<int:pk>/edit/", views.dashboard_page_form, name="dashboard_page_edit"),
    path("pages/<int:pk>/delete/", views.dashboard_page_delete, name="dashboard_page_delete"),

    # Reviews, Inquiries, Newsletters
    path("reviews/", views.dashboard_reviews, name="dashboard_reviews"),
    path("reviews/<int:pk>/toggle/", views.dashboard_review_toggle_active, name="dashboard_review_toggle"),
    path("reviews/<int:pk>/delete/", views.dashboard_review_delete, name="dashboard_review_delete"),
    path("inquiries/", views.dashboard_inquiries, name="dashboard_inquiries"),
    path("inquiries/<int:pk>/toggle/", views.dashboard_inquiry_toggle, name="dashboard_inquiry_toggle"),
    path("inquiries/<int:pk>/delete/", views.dashboard_inquiry_delete, name="dashboard_inquiry_delete"),
    path("newsletters/", views.dashboard_newsletters, name="dashboard_newsletters"),
    path("newsletters/add/", views.dashboard_newsletter_form, name="dashboard_newsletter_add"),
    path("newsletters/<int:pk>/edit/", views.dashboard_newsletter_form, name="dashboard_newsletter_edit"),
    path("newsletters/<int:pk>/delete/", views.dashboard_newsletter_delete, name="dashboard_newsletter_delete"),
]
