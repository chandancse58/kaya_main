from django.urls import path
from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("shop/", views.category_detail, name="shop"),
    path("products/category/<slug:slug>/", views.category_detail, name="product_category_view"),
    path("product/<slug:slug>/", views.product_detail, name="product_detail"),
    path("product/<slug:slug>/quick-view/", views.product_quick_view, name="product_quick_view"),
    path("aboutus/", views.aboutus, name="aboutus"),
    path("contact-us/", views.contactus, name="contact-us"),
    path("return-policy/", views.policy_page, {"slug": "return-policy"}, name="return_policy"),
    path("shipping-policy/", views.policy_page, {"slug": "shipping-policy"}, name="shipping_policy"),
    path("privacy-policy/", views.policy_page, {"slug": "privacy-policy"}, name="privacy_policy"),
    path("terms-of-service/", views.policy_page, {"slug": "terms-of-service"}, name="terms_of_service"),
    path("cart/", views.cart_view, name="cart_view"),
    path("cart/add/<slug:slug>/", views.add_to_cart, name="add_to_cart"),
    path("cart/update/", views.update_cart, name="update_cart"),
    path("cart/remove/<int:item_id>/", views.remove_cart_item, name="remove_cart_item"),
    path("checkout/", views.checkout_view, name="checkout"),
]
