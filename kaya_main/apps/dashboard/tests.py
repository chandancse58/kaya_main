from datetime import timedelta
from decimal import Decimal
from unittest.mock import MagicMock, patch

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import Customer
from contact.models import ContactMessage
from newsletters.models import Newsletter, NewsletterSubscriber
from orders.models import Coupon, Order, OrderItem, Payment
from products.models import CustomerAddresses, Product, ProductCategory, ProductImage, ProductVariant
from site_settings.models import InformationPage, WebsiteSetting


@override_settings(OTP_DEV_FALLBACK=True)
class KayaEcommerceEndToEndTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client()
        self.staff_user = Customer.objects.create_superuser(
            username="staffadmin",
            email="staff@kaya.test",
            mobile="9876500001",
            password="StrongPassword@123",
        )
        self.site_setting = WebsiteSetting.objects.create(
            site_title="Kaya Fashion",
            email="support@kaya.test",
            contact_number="9999999999",
            address="Mumbai",
            city="Thane",
            instagram_url="https://instagram.com/kayafashion",
            facebook_url="https://facebook.com/kayafashion",
            youtube_url="https://youtube.com/@kayafashion",
            pinterest_url="https://pinterest.com/kayafashion",
            whatsapp_url="https://wa.me/919999999999",
        )
        self.info_about = InformationPage.objects.create(
            title="About Us",
            slug="about-us",
            description="<p>About Kaya</p>",
            is_active=True,
        )
        self.info_contact = InformationPage.objects.create(
            title="Contact Us",
            slug="contact-us",
            description="<p>Contact Kaya</p>",
            is_active=True,
        )
        self.category = ProductCategory.objects.create(
            name="Banarasi Silk",
            slug="banarasi-silk",
            title="Banarasi Silk Sarees",
            thumbnail_image=SimpleUploadedFile("cat.jpg", b"filecontent", content_type="image/jpeg"),
        )
        self.product = Product.objects.create(
            name="Royal Crimson Banarasi Saree",
            slug="royal-crimson-banarasi-saree",
            product_image=SimpleUploadedFile("prod.jpg", b"filecontent", content_type="image/jpeg"),
            category=self.category,
            quantity="10",
            description="Handwoven silk saree",
            status="published",
            productcode="KAYA-101",
            mrp_price="2499",
            dist_price=Decimal("1499.00"),
            is_new_product=True,
            is_popular=True,
        )
        self.coupon = Coupon.objects.create(
            code="KAYA10",
            discount_type="PERCENTAGE",
            discount_value=Decimal("10.00"),
            min_order_amount=Decimal("500.00"),
            end_date=timezone.now() + timedelta(days=30),
            is_active=True,
        )
        self.newsletter = Newsletter.objects.create(
            title="Festive Silk Guide",
            slug="festive-silk-guide",
            short_description="How to drape Kanjeevaram & Banarasi sarees.",
            textbox="<p>Full styling guide</p>",
            status="published",
        )

    def test_storefront_pages_render(self):
        for url in [
            reverse("home"),
            reverse("shop"),
            reverse("product_category_view", args=[self.category.slug]),
            reverse("product_detail", args=[self.product.slug]),
            reverse("product_quick_view", args=[self.product.slug]),
            reverse("aboutus"),
            reverse("contact-us"),
            reverse("return_policy"),
            reverse("shipping_policy"),
            reverse("privacy_policy"),
            reverse("terms_of_service"),
            reverse("info_page_detail", args=["return-policy"]),
            reverse("info_page_detail", args=["shipping-policy"]),
            reverse("info_page_detail", args=["privacy-policy"]),
            reverse("info_page_detail", args=["terms-of-service"]),
            reverse("cart_view"),
            reverse("wishlist_view"),
            reverse("newsletter_detail", args=[self.newsletter.pk]),
            reverse("login"),
            reverse("mobile_otp_login"),
            reverse("customer_register"),
        ]:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, f"Expected 200 for {url}, got {resp.status_code}")
            if url == reverse("home"):
                home_raw = resp.content.decode()
                self.assertIn('class="kaya-collection-card"', home_raw)
                self.assertIn("Explore Collection", home_raw)
                footer_html = home_raw.split('<footer class="kaya-footer', 1)[1]
                self.assertNotIn(">Wishlist<", footer_html)
                self.assertNotIn(">Shopping Bag<", footer_html)
                for title in ("Return Policy", "Shipping Policy", "Privacy Policy", "Terms of Service"):
                    self.assertIn(title, footer_html)
                for social_href in (
                    "https://instagram.com/kayafashion",
                    "https://facebook.com/kayafashion",
                    "https://youtube.com/@kayafashion",
                    "https://pinterest.com/kayafashion",
                    "https://wa.me/919999999999",
                ):
                    self.assertIn(social_href, footer_html)
            elif url == reverse("shop"):
                shop_raw = resp.content.decode()
                self.assertIn("--kaya-brand: #7d2248;", shop_raw)
                self.assertIn("background-color: var(--kaya-brand) !important;", shop_raw)
                self.assertNotIn("badge bg-dark", shop_raw)
            elif url == reverse("product_detail", args=[self.product.slug]):
                pdp_raw = resp.content.decode()
                self.assertIn('id="pdpBuyNowBtn" name="action_type" value="buy_now" class="btn btn-outline-kaya', pdp_raw)
                self.assertIn("background-color: var(--kaya-brand) !important;", pdp_raw)
                self.assertIn(".variant-pill.active", pdp_raw)

    def test_wishlist_contact_and_newsletter_subscribe(self):
        # Toggle wishlist
        resp = self.client.post(
            reverse("toggle_wishlist", args=[self.product.slug]),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()["added"])
        self.assertEqual(resp.json()["count"], 1)

        # Contact page renders dynamic company address + Google Map embed
        contact_get = self.client.get(reverse("contact-us"))
        self.assertEqual(contact_get.status_code, 200)
        self.assertContains(contact_get, "Mumbai, Thane")
        self.assertContains(contact_get, "maps.google.com/maps?q=Mumbai%2C+Thane")

        # Contact message
        resp = self.client.post(reverse("contact-us"), {
            "name": "Priya",
            "email": "priya@example.com",
            "phone": "9876543210",
            "subject": "Order help",
            "message": "Need saree care tips",
        })
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(ContactMessage.objects.count(), 1)

        # Newsletter subscribe
        resp = self.client.post(
            reverse("newsletter_subscribe"),
            {"email": "reader@example.com"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(NewsletterSubscriber.objects.filter(email="reader@example.com").exists())

    @patch("accounts.sms_service._get_twilio_verify_service", return_value=None)
    def test_mobile_otp_login_and_guest_cart_merge_and_cod_checkout(self, _mock_twilio):
        # 1. Guest adds item to cart
        add_resp = self.client.post(
            reverse("add_to_cart", args=[self.product.slug]),
            {"quantity": "2"},
        )
        self.assertEqual(add_resp.status_code, 302)

        # 2. Checkout redirects unauthenticated user to mobile OTP login
        chk_resp = self.client.get(reverse("checkout"))
        self.assertRedirects(chk_resp, reverse("mobile_otp_login"))

        # 3. Send OTP
        send_resp = self.client.post(reverse("mobile_otp_login"), {
            "action": "send_otp",
            "mobile": "9876543211",
            "full_name": "Ananya Sharma",
            "email": "ananya@example.com",
            "terms": "on",
        })
        self.assertRedirects(send_resp, reverse("mobile_otp_login"))
        otp_code = self.client.session.get("otp_dev_code")
        self.assertTrue(otp_code and len(otp_code) == 6)

        # 4. Verify wrong OTP fails
        bad_resp = self.client.post(reverse("mobile_otp_login"), {
            "action": "verify_otp",
            "otp": "000000",
        })
        self.assertRedirects(bad_resp, reverse("mobile_otp_login"))

        # 5. Verify valid OTP creates Customer, logs in, merges cart, and redirects to checkout
        ok_resp = self.client.post(reverse("mobile_otp_login"), {
            "action": "verify_otp",
            "otp": otp_code,
        })
        self.assertRedirects(ok_resp, reverse("checkout"))
        customer = Customer.objects.get(mobile="9876543211")
        self.assertEqual(self.client.session.get("customer_id"), customer.pk)

        # 5b. Verify CustomerAddresses from DB pre-fills checkout page
        existing_customer = Customer.objects.get(mobile="9876543211")
        CustomerAddresses.objects.create(
            customer_id=existing_customer.pk,
            full_name="Ananya DB",
            phone="9876543211",
            email="ananya@example.com",
            address="101 Heritage Lane",
            city="Badlapur",
            state="Maharashtra",
            pincode="421503",
            is_default=True,
        )
        chk_prefill = self.client.get(reverse("checkout"))
        self.assertContains(chk_prefill, "101 Heritage Lane")
        self.assertContains(chk_prefill, "421503")

        # 6. Apply coupon on checkout
        coupon_resp = self.client.post(reverse("apply_coupon"), {"code": "KAYA10"})
        self.assertRedirects(coupon_resp, reverse("checkout"))
        order = Order.objects.filter(customer=customer, order_status="PENDING").first()
        self.assertIsNotNone(order)
        # 2 * 1499 = 2998; 10% = 299.80; total = 2698.20
        self.assertEqual(order.subtotal, Decimal("2998.00"))
        self.assertEqual(order.discount_amount, Decimal("299.80"))
        self.assertEqual(order.total_amount, Decimal("2698.20"))

        # 7. Place COD order
        cod_resp = self.client.post(reverse("redirect_to_razorpay"), {
            "full_name": "Ananya Sharma",
            "address": "22 MG Road",
            "city": "Pune",
            "state": "Maharashtra",
            "pincode": "411001",
            "payment_method": "COD",
        })
        self.assertRedirects(cod_resp, reverse("order_confirmation", args=[order.pk]))
        order.refresh_from_db()
        self.assertEqual(order.order_status, "PROCESSING")
        self.assertEqual(Payment.objects.filter(order=order, payment_method="COD").count(), 1)
        self.assertEqual(list(order.status_logs.values_list("status", flat=True)), ["PENDING", "PROCESSING"])
        cust_order_detail = self.client.get(reverse("customer_order_detail", args=[order.pk]))
        self.assertEqual(cust_order_detail.status_code, 200)
        self.assertContains(cust_order_detail, "Order Status Timeline")
        self.assertContains(cust_order_detail, "Cash on Delivery order confirmed")

        # 7b. Staff marks COD order as PAID with transaction_id & bank_details
        order.order_status = "PENDING"
        order.save(update_fields=["order_status"])
        cod_pay_before = Payment.objects.get(order=order, payment_method="COD")
        old_updated_at = cod_pay_before.updated_at

        staff_client = Client()
        staff_client.force_login(self.staff_user)
        cod_update_resp = staff_client.post(reverse("dashboard_order_detail", args=[order.pk]), {
            "order_status": "PENDING",
            "payment_status": "PAID",
            "transaction_id": "UTR-HDFC-998811",
            "bank_details": "HDFC Bank Current A/c - Cash collected",
            "courier_name": "",
            "tracking_number": "",
            "notes": "COD amount settled",
        })
        self.assertRedirects(cod_update_resp, reverse("dashboard_order_detail", args=[order.pk]))
        order.refresh_from_db()
        cod_pay_after = Payment.objects.get(order=order, payment_method="COD")
        self.assertEqual(order.payment_status, "PAID")
        self.assertEqual(order.order_status, "PROCESSING")
        self.assertTrue(order.stock_deducted)
        self.product.refresh_from_db()
        self.assertEqual(self.product.quantity, "8")
        self.assertEqual(cod_pay_after.transaction_id, "UTR-HDFC-998811")
        self.assertEqual(cod_pay_after.bank_details, "HDFC Bank Current A/c - Cash collected")
        self.assertEqual(cod_pay_after.status, "success")
        self.assertGreaterEqual(cod_pay_after.updated_at, old_updated_at)
        admin_cod_page = staff_client.get(reverse("dashboard_order_detail", args=[order.pk]))
        self.assertContains(admin_cod_page, "UTR-HDFC-998811")
        self.assertContains(admin_cod_page, "HDFC Bank Current A/c - Cash collected")

        # 8. Customer can see & download invoice from profile / orders
        prof_resp = self.client.get(reverse("customer_profile"))
        self.assertEqual(prof_resp.status_code, 200)
        self.assertContains(prof_resp, reverse("customer_order_invoice_download", args=[order.pk]))
        cust_inv = self.client.get(reverse("customer_order_invoice_download", args=[order.pk]))
        self.assertEqual(cust_inv.status_code, 200)
        self.assertEqual(cust_inv["Content-Type"], "application/pdf")
        self.assertIn(f"Invoice-{order.order_number}.pdf", cust_inv["Content-Disposition"])
        self.assertTrue(cust_inv.content.startswith(b"%PDF-"))

        # Unauthenticated and other customers cannot download someone else's invoice
        anon_resp = Client().get(reverse("customer_order_invoice_download", args=[order.pk]))
        self.assertEqual(anon_resp.status_code, 302)

        other_customer = Customer.objects.create_user(
            username="othercust",
            email="other@kaya.test",
            mobile="9876599999",
            password="StrongPassword@123",
        )
        other_client = Client()
        other_client.force_login(other_customer)
        other_resp = other_client.get(reverse("customer_order_invoice_download", args=[order.pk]))
        self.assertEqual(other_resp.status_code, 404)

    @patch("orders.views.get_razorpay_client")
    @patch("accounts.sms_service._get_twilio_verify_service", return_value=None)
    def test_razorpay_checkout_and_verification(self, _mock_twilio, mock_rzp_factory):
        mock_client = MagicMock()
        mock_client.order.create.return_value = {"id": "order_RZP123", "amount": 149900, "status": "created"}
        mock_client.payment.fetch.return_value = {
            "id": "pay_RZP999",
            "order_id": "order_RZP123",
            "amount": 149900,
            "currency": "INR",
            "status": "captured",
        }
        mock_rzp_factory.return_value = mock_client

        # Add item & login via OTP
        self.client.post(reverse("add_to_cart", args=[self.product.slug]), {"quantity": "1"})
        self.client.post(reverse("mobile_otp_login"), {
            "action": "send_otp",
            "mobile": "9876543212",
            "email": "meera@example.com",
            "terms": "on",
        })
        otp_code = self.client.session["otp_dev_code"]
        self.client.post(reverse("mobile_otp_login"), {"action": "verify_otp", "otp": otp_code})

        rzp_page = self.client.post(reverse("redirect_to_razorpay"), {
            "full_name": "Meera Nair",
            "address": "10 Link Road",
            "city": "Mumbai",
            "state": "Maharashtra",
            "pincode": "400001",
            "payment_method": "RAZORPAY",
        })
        self.assertEqual(rzp_page.status_code, 200)

        verify_resp = self.client.post(reverse("razorpay_payment_return"), {
            "razorpay_order_id": "order_RZP123",
            "razorpay_payment_id": "pay_RZP999",
            "razorpay_signature": "sig_valid",
        })
        order = Order.objects.get(razorpay_order_id="order_RZP123")
        self.assertRedirects(verify_resp, reverse("order_confirmation", args=[order.pk]))
        order.refresh_from_db()
        self.assertEqual(order.payment_status, "PAID")
        self.assertEqual(order.order_status, "PROCESSING")
        self.assertTrue(order.stock_deducted)
        self.product.refresh_from_db()
        self.assertEqual(self.product.quantity, "9")

        # Stock depletion -> Out of Stock on frontend & restore on cancel
        limited_prod = Product.objects.create(
            name="Limited Patola Silk",
            slug="limited-patola-silk",
            product_image=SimpleUploadedFile("patola.jpg", b"patola", content_type="image/jpeg"),
            category=self.category,
            quantity="2",
            description="Limited edition saree",
            status="published",
            productcode="PAT-001",
            dist_price=Decimal("2499.00"),
            is_new_product=True,
        )
        limited_var = ProductVariant.objects.create(
            product=limited_prod,
            category=self.category,
            sku="PAT-RED-FREE",
            color="Red",
            size="Free",
            quantity=2,
            is_active=True,
        )
        self.assertEqual(
            self.client.post(
                reverse("add_to_cart", args=[limited_prod.slug]),
                {"quantity": "2", "variant_id": str(limited_var.pk)},
            ).status_code,
            302,
        )
        self.client.post(reverse("redirect_to_razorpay"), {
            "full_name": "Meera Nair",
            "address": "10 Link Road",
            "city": "Mumbai",
            "state": "Maharashtra",
            "pincode": "400001",
            "payment_method": "COD",
        })
        limited_var.refresh_from_db()
        limited_prod.refresh_from_db()
        self.assertEqual(limited_var.quantity, 0)
        self.assertEqual(limited_prod.quantity, "0")
        self.assertEqual(limited_prod.status, "out_of_stock")
        self.assertTrue(limited_prod.is_out_of_stock)

        # Storefront shows "Out of Stock" and blocks adding to cart
        self.assertContains(self.client.get(reverse("home")), "Out of Stock")
        self.assertContains(self.client.get(reverse("shop")), "Out of Stock")
        self.assertContains(self.client.get(reverse("product_detail", args=[limited_prod.slug])), "Out of Stock")
        self.assertContains(self.client.get(reverse("product_quick_view", args=[limited_prod.slug])), "Out of Stock")
        oos_add = self.client.post(
            reverse("add_to_cart", args=[limited_prod.slug]),
            {"quantity": "1", "variant_id": str(limited_var.pk)},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(oos_add.status_code, 400)

        # Admin cancelling that order restores stock cleanly
        limited_order = Order.objects.filter(items__product=limited_prod).order_by("-id").first()
        st_client = Client()
        st_client.force_login(self.staff_user)
        st_client.post(reverse("dashboard_order_detail", args=[limited_order.pk]), {
            "order_status": "CANCELLED",
            "payment_status": "UNPAID",
            "courier_name": "",
            "tracking_number": "",
            "notes": "Cancelled by buyer",
        })
        limited_var.refresh_from_db()
        limited_prod.refresh_from_db()
        self.assertEqual(limited_var.quantity, 2)
        self.assertEqual(limited_prod.quantity, "2")
        self.assertEqual(limited_prod.status, "published")

        # Product list renders color variant swatches & SKUs, and adding selected color adds exact SKU/image/details to cart & orders
        limited_var_grn = ProductVariant.objects.create(
            product=limited_prod,
            category=self.category,
            sku="PAT-GRN-FREE",
            color="Green",
            size="Free",
            quantity=3,
            is_active=True,
        )
        red_img = ProductImage.objects.create(
            product=limited_prod,
            variant=limited_var,
            image=SimpleUploadedFile("patola_red_var.jpg", b"redimg", content_type="image/jpeg"),
            is_primary=True,
            is_active=True,
        )
        grn_img = ProductImage.objects.create(
            product=limited_prod,
            variant=limited_var_grn,
            image=SimpleUploadedFile("patola_grn_var.jpg", b"grnimg", content_type="image/jpeg"),
            is_primary=True,
            is_active=True,
        )
        shop_html = self.client.get(reverse("shop")).content.decode()
        self.assertIn('class="kaya-card-swatch js-card-variant-swatch', shop_html)
        self.assertIn('data-variant-sku="PAT-RED-FREE"', shop_html)
        self.assertIn('data-variant-sku="PAT-GRN-FREE"', shop_html)
        pdp_grn = self.client.get(reverse("product_detail", args=[limited_prod.slug]) + f"?variant={limited_var_grn.pk}")
        self.assertContains(pdp_grn, 'id="pdpSelectedSku">PAT-GRN-FREE</span>')

        # AJAX add-to-cart returns mini_cart_html containing exact variant image & SKU
        self.client.post(
            reverse("add_to_cart", args=[limited_prod.slug]),
            {"quantity": "1", "variant_id": str(limited_var.pk)},
        )
        grn_add_resp = self.client.post(
            reverse("add_to_cart", args=[limited_prod.slug]),
            {"quantity": "1", "variant_id": str(limited_var_grn.pk)},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(grn_add_resp.status_code, 200)
        grn_add_data = grn_add_resp.json()
        self.assertIn(red_img.image.url, grn_add_data["mini_cart_html"])
        self.assertIn(grn_img.image.url, grn_add_data["mini_cart_html"])

        # Cart & Checkout pages render exact color variant images & details
        for url_name in ("cart_view", "checkout"):
            page_html = self.client.get(reverse(url_name)).content.decode()
            self.assertIn(red_img.image.url, page_html)
            self.assertIn(grn_img.image.url, page_html)
            self.assertIn("PAT-RED-FREE", page_html)
            self.assertIn("PAT-GRN-FREE", page_html)

        self.client.post(reverse("redirect_to_razorpay"), {
            "full_name": "Meera Nair",
            "address": "10 Link Road",
            "city": "Mumbai",
            "state": "Maharashtra",
            "pincode": "400001",
            "payment_method": "COD",
        })
        multi_var_order = Order.objects.filter(items__product_sku="PAT-GRN-FREE").order_by("-id").first()
        self.assertIsNotNone(multi_var_order)
        self.assertEqual(multi_var_order.items.count(), 2)
        self.assertEqual(
            multi_var_order.items.get(product_sku="PAT-RED-FREE").product_name,
            "Limited Patola Silk (Red, Free)",
        )
        self.assertEqual(
            multi_var_order.items.get(product_sku="PAT-GRN-FREE").product_name,
            "Limited Patola Silk (Green, Free)",
        )
        # Order confirmation, Customer order detail, Admin order detail & HTML invoice show exact variant images & colors
        conf_html = self.client.get(reverse("order_confirmation", args=[multi_var_order.pk])).content.decode()
        acct_html = self.client.get(reverse("customer_order_detail", args=[multi_var_order.pk])).content.decode()
        adm_html = st_client.get(reverse("dashboard_order_detail", args=[multi_var_order.pk])).content.decode()
        inv_html = st_client.get(reverse("dashboard_order_invoice", args=[multi_var_order.pk])).content.decode()
        for detail_html in (conf_html, acct_html, adm_html, inv_html):
            self.assertIn(red_img.image.url, detail_html)
            self.assertIn(grn_img.image.url, detail_html)
            self.assertIn("PAT-RED-FREE", detail_html)
            self.assertIn("PAT-GRN-FREE", detail_html)

        limited_var.refresh_from_db()
        limited_var_grn.refresh_from_db()
        self.assertEqual(limited_var.quantity, 1)
        self.assertEqual(limited_var_grn.quantity, 2)

    def test_admin_dashboard_access_and_views(self):
        # Unauthenticated redirected to kyadmin login; old /dashboard/ path removed
        old_resp = self.client.get("/dashboard/")
        self.assertEqual(old_resp.status_code, 404)
        resp = self.client.get(reverse("dashboard_home"))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp.url, "/kyadmin/login/")

        # Login as staff
        login_resp = self.client.post(reverse("dashboard_login"), {
            "username": "staffadmin",
            "password": "StrongPassword@123",
        })
        self.assertRedirects(login_resp, reverse("dashboard_home"))

        # Ensure guest order (customer=None) in recent_orders does not break /dashboard/
        guest_order = Order.objects.create(
            customer=None,
            billing_address="Walk-in Guest",
            shipping_address="Walk-in Guest",
            subtotal=Decimal("500.00"),
            total_amount=Decimal("500.00"),
            order_status="PROCESSING",
            payment_status="PAID",
        )
        home_with_guest = self.client.get(reverse("dashboard_home"))
        self.assertEqual(home_with_guest.status_code, 200)
        self.assertContains(home_with_guest, guest_order.order_number)
        self.assertContains(home_with_guest, "Guest")

        for url in [
            reverse("dashboard_home"),
            reverse("dashboard_products"),
            reverse("dashboard_product_add"),
            reverse("dashboard_categories"),
            reverse("dashboard_orders"),
            reverse("dashboard_customers"),
            reverse("dashboard_coupons"),
            reverse("dashboard_settings"),
            reverse("dashboard_reviews"),
            reverse("dashboard_inquiries"),
            reverse("dashboard_newsletters"),
        ]:
            page = self.client.get(url)
            self.assertEqual(page.status_code, 200, f"Dashboard URL {url} failed with {page.status_code}")

        # Verify order detail & invoice update flow in admin panel
        order = Order.objects.create(
            customer=self.staff_user,
            billing_address="Test Address",
            shipping_address="Test Address",
            subtotal=Decimal("1000.00"),
            total_amount=Decimal("1000.00"),
            order_status="PROCESSING",
            payment_status="PAID",
        )
        OrderItem.objects.create(
            order=order,
            product=self.product,
            product_name=self.product.name,
            product_sku=self.product.productcode,
            unit_price=Decimal("1000.00"),
            quantity=1,
            total_price=Decimal("1000.00"),
        )
        detail_resp = self.client.post(reverse("dashboard_order_detail", args=[order.pk]), {
            "order_status": "SHIPPED",
            "payment_status": "PAID",
            "courier_name": "Delhivery",
            "tracking_number": "AWB998877",
            "notes": "Dispatched",
        })
        self.assertRedirects(detail_resp, reverse("dashboard_order_detail", args=[order.pk]))
        order.refresh_from_db()
        self.assertEqual(order.order_status, "SHIPPED")
        self.assertEqual(order.tracking_number, "AWB998877")

        # Update to DELIVERED and verify full OrderStatusLog audit trail
        self.client.post(reverse("dashboard_order_detail", args=[order.pk]), {
            "order_status": "DELIVERED",
            "payment_status": "PAID",
            "courier_name": "Delhivery",
            "tracking_number": "AWB998877",
            "notes": "Delivered to customer",
        })
        self.assertEqual(
            list(order.status_logs.values_list("status", flat=True)),
            ["PROCESSING", "SHIPPED", "DELIVERED"],
        )
        self.assertEqual(order.status_logs.get(status="SHIPPED").changed_by, self.staff_user)
        admin_detail_page = self.client.get(reverse("dashboard_order_detail", args=[order.pk]))
        self.assertContains(admin_detail_page, "Order Status Log")
        self.assertContains(admin_detail_page, "Courier: Delhivery | Tracking: AWB998877")
        self.assertContains(admin_detail_page, "Delivered to customer")

        inv_resp = self.client.get(reverse("dashboard_order_invoice", args=[order.pk]))
        self.assertEqual(inv_resp.status_code, 200)
        self.assertContains(inv_resp, f"INV-{order.order_number}")

        inv_dl = self.client.get(reverse("dashboard_order_invoice_download", args=[order.pk]))
        self.assertEqual(inv_dl.status_code, 200)
        self.assertEqual(inv_dl["Content-Type"], "application/pdf")
        self.assertIn(f'Invoice-{order.order_number}.pdf', inv_dl["Content-Disposition"])
        self.assertTrue(inv_dl.content.startswith(b"%PDF-"))

        lbl_resp = self.client.get(reverse("dashboard_order_label", args=[order.pk]))
        self.assertEqual(lbl_resp.status_code, 200)
        self.assertContains(lbl_resp, "DELIVER TO")
        self.assertContains(lbl_resp, "AWB998877")
        self.assertContains(lbl_resp, "<svg")

        lbl_dl = self.client.get(reverse("dashboard_order_label_download", args=[order.pk]))
        self.assertEqual(lbl_dl.status_code, 200)
        self.assertEqual(lbl_dl["Content-Type"], "application/pdf")
        self.assertIn(f'Label-{order.order_number}.pdf', lbl_dl["Content-Disposition"])
        self.assertTrue(lbl_dl.content.startswith(b"%PDF-"))

        # Multi-variant product create & edit via kyadmin/products/
        add_form_page = self.client.get(reverse("dashboard_product_add"))
        self.assertContains(add_form_page, 'id="addVariantRowBtn"')
        self.assertContains(add_form_page, 'id="emptyVariantRowTemplate"')

        create_resp = self.client.post(reverse("dashboard_product_add"), {
            "name": "Royal Kanjivaram Saree",
            "productcode": "KANJ-001",
            "slug": "royal-kanjivaram-saree",
            "category": str(self.category.pk),
            "description": "Handwoven silk",
            "quantity": "15",
            "mrp_price": "2499",
            "dist_price": "1999.00",
            "status": "published",
            "is_active": "on",
            "variants-TOTAL_FORMS": "3",
            "variants-INITIAL_FORMS": "0",
            "variants-MIN_NUM_FORMS": "0",
            "variants-MAX_NUM_FORMS": "1000",
            "variants-0-sku": "KANJ-RED-FREE",
            "variants-0-size": "Free",
            "variants-0-color": "Red",
            "variants-0-quantity": "5",
            "variants-0-is_active": "on",
            "variants-1-sku": "KANJ-GRN-FREE",
            "variants-1-size": "Free",
            "variants-1-color": "Green",
            "variants-1-quantity": "4",
            "variants-1-is_active": "on",
            "variants-2-sku": "KANJ-PNK-FREE",
            "variants-2-size": "Free",
            "variants-2-color": "Pink",
            "variants-2-quantity": "6",
            "variants-2-is_active": "on",
            "upload_batch_target_0": "row:0",
            "upload_batch_files_0": [
                SimpleUploadedFile("red1.jpg", b"red1data", content_type="image/jpeg"),
                SimpleUploadedFile("red2.jpg", b"red2data", content_type="image/jpeg"),
            ],
            "upload_batch_default_0": "on",
            "upload_batch_target_1": "row:1",
            "upload_batch_files_1": [
                SimpleUploadedFile("grn1.jpg", b"grn1data", content_type="image/jpeg"),
            ],
            "upload_batch_default_1": "on",
        })
        self.assertRedirects(create_resp, reverse("dashboard_products"))
        created_prod = Product.objects.get(slug="royal-kanjivaram-saree")
        self.assertEqual(created_prod.variants.count(), 3)
        v_red = created_prod.variants.get(sku="KANJ-RED-FREE")
        v_grn = created_prod.variants.get(sku="KANJ-GRN-FREE")
        self.assertEqual(ProductImage.objects.filter(product=created_prod, variant=v_red).count(), 2)
        self.assertEqual(ProductImage.objects.filter(product=created_prod, variant=v_grn).count(), 1)
        self.assertEqual(ProductImage.objects.filter(product=created_prod, variant=v_red, is_primary=True).count(), 1)
        self.assertEqual(ProductImage.objects.filter(product=created_prod, variant=v_grn, is_primary=True).count(), 1)
        red_imgs = list(ProductImage.objects.filter(product=created_prod, variant=v_red).order_by("id"))

        v_list = list(created_prod.variants.order_by("id"))
        edit_resp = self.client.post(reverse("dashboard_product_edit", args=[created_prod.pk]), {
            "name": "Royal Kanjivaram Saree",
            "productcode": "KANJ-001",
            "slug": "royal-kanjivaram-saree",
            "category": str(self.category.pk),
            "description": "Handwoven silk",
            "quantity": "15",
            "mrp_price": "2499",
            "dist_price": "1999.00",
            "status": "published",
            "is_active": "on",
            "variants-TOTAL_FORMS": "4",
            "variants-INITIAL_FORMS": "3",
            "variants-MIN_NUM_FORMS": "0",
            "variants-MAX_NUM_FORMS": "1000",
            "variants-0-id": str(v_list[0].pk),
            "variants-0-sku": "KANJ-RED-FREE",
            "variants-0-size": "Free",
            "variants-0-color": "Crimson Red",
            "variants-0-quantity": "12",
            "variants-0-is_active": "on",
            "variants-1-id": str(v_list[1].pk),
            "variants-1-sku": "KANJ-GRN-FREE",
            "variants-1-size": "Free",
            "variants-1-color": "Green",
            "variants-1-quantity": "4",
            "variants-1-is_active": "on",
            "variants-2-id": str(v_list[2].pk),
            "variants-2-sku": "KANJ-PNK-FREE",
            "variants-2-size": "Free",
            "variants-2-color": "Pink",
            "variants-2-quantity": "6",
            "variants-2-DELETE": "on",
            "variants-3-sku": "KANJ-BLU-FREE",
            "variants-3-size": "Free",
            "variants-3-color": "Blue",
            "variants-3-quantity": "8",
            "variants-3-is_active": "on",
            f"default_image_for_{v_red.pk}": str(red_imgs[1].pk),
        })
        self.assertRedirects(edit_resp, reverse("dashboard_products"))
        self.assertEqual(created_prod.variants.count(), 3)
        self.assertEqual(created_prod.variants.get(sku="KANJ-RED-FREE").color, "Crimson Red")
        self.assertEqual(created_prod.variants.get(sku="KANJ-RED-FREE").quantity, 12)
        self.assertTrue(created_prod.variants.filter(sku="KANJ-BLU-FREE").exists())
        self.assertFalse(created_prod.variants.filter(sku="KANJ-PNK-FREE").exists())
        red_imgs[0].refresh_from_db()
        red_imgs[1].refresh_from_db()
        self.assertFalse(red_imgs[0].is_primary)
        self.assertTrue(red_imgs[1].is_primary)
        self.assertTrue(ProductImage.objects.get(product=created_prod, variant=v_grn).is_primary)
        pdp_resp = self.client.get(reverse("product_detail", args=[created_prod.slug]))
        self.assertEqual(pdp_resp.status_code, 200)
        self.assertContains(pdp_resp, 'data-is-primary="1"')

        # Second product in same category with same name auto-gets unique slug & direct variant_row_files upload
        dup_prod_resp = self.client.post(reverse("dashboard_product_add"), {
            "name": "Royal Kanjivaram Saree",
            "productcode": "KANJ-002",
            "slug": "",
            "category": str(self.category.pk),
            "description": "Same category, second saree with new SKUs",
            "quantity": "10",
            "mrp_price": "2599",
            "dist_price": "2099.00",
            "status": "published",
            "is_active": "on",
            "save_action": "continue",
            "variants-TOTAL_FORMS": "2",
            "variants-INITIAL_FORMS": "0",
            "variants-MIN_NUM_FORMS": "0",
            "variants-MAX_NUM_FORMS": "1000",
            "variants-0-sku": "KANJ2-MRN-FREE",
            "variants-0-size": "Free",
            "variants-0-color": "Maroon",
            "variants-0-quantity": "5",
            "variants-0-is_active": "on",
            "variants-1-sku": "KANJ2-GLD-FREE",
            "variants-1-size": "Free",
            "variants-1-color": "Gold",
            "variants-1-quantity": "5",
            "variants-1-is_active": "on",
            "variant_row_files_0": [SimpleUploadedFile("maroon.jpg", b"mrn", content_type="image/jpeg")],
            "variant_row_files_1": [SimpleUploadedFile("gold.jpg", b"gld", content_type="image/jpeg")],
        })
        second_prod = Product.objects.get(productcode="KANJ-002")
        self.assertEqual(second_prod.slug, "royal-kanjivaram-saree-2")
        self.assertRedirects(dup_prod_resp, reverse("dashboard_product_edit", args=[second_prod.pk]))
        self.assertEqual(second_prod.variants.count(), 2)
        self.assertEqual(
            ProductImage.objects.filter(product=second_prod, variant__sku="KANJ2-MRN-FREE", is_primary=True).count(),
            1,
        )
        self.assertEqual(
            ProductImage.objects.filter(product=second_prod, variant__sku="KANJ2-GLD-FREE", is_primary=True).count(),
            1,
        )

        # Duplicate SKU in the same submission returns form error cleanly instead of IntegrityError
        dup_sku_resp = self.client.post(reverse("dashboard_product_add"), {
            "name": "Duplicate SKU Guard",
            "productcode": "DUP-01",
            "category": str(self.category.pk),
            "description": "Test",
            "quantity": "2",
            "dist_price": "999.00",
            "status": "published",
            "variants-TOTAL_FORMS": "2",
            "variants-INITIAL_FORMS": "0",
            "variants-MIN_NUM_FORMS": "0",
            "variants-MAX_NUM_FORMS": "1000",
            "variants-0-sku": "SAME-SKU-1",
            "variants-0-color": "Red",
            "variants-0-quantity": "1",
            "variants-1-sku": "SAME-SKU-1",
            "variants-1-color": "Blue",
            "variants-1-quantity": "1",
        })
        self.assertEqual(dup_sku_resp.status_code, 200)
        self.assertContains(dup_sku_resp, "Please correct the duplicate data for sku.")

        # is_active=1 default & inactive hiding / frontend blocking / admin reactivation
        self.assertTrue(second_prod.is_active)
        self.assertTrue(self.category.is_active)

        # Toggle product to is_active=0 -> hidden & blocked on storefront, visible in kyadmin to re-activate
        toggle_off = self.client.post(reverse("dashboard_product_toggle", args=[second_prod.pk]))
        self.assertRedirects(toggle_off, reverse("dashboard_products"))
        second_prod.refresh_from_db()
        self.assertFalse(second_prod.is_active)

        public_c = Client()
        self.assertEqual(public_c.get(reverse("product_detail", args=[second_prod.slug])).status_code, 404)
        self.assertEqual(public_c.get(reverse("product_quick_view", args=[second_prod.slug])).status_code, 404)
        self.assertEqual(public_c.post(reverse("add_to_cart", args=[second_prod.slug]), {"quantity": "1"}).status_code, 404)
        self.assertEqual(public_c.post(reverse("toggle_wishlist", args=[second_prod.slug])).status_code, 404)
        self.assertNotContains(public_c.get(reverse("shop")), second_prod.productcode)

        # Admin still sees inactive product in kyadmin/products/ and can reactivate it to is_active=1
        admin_inactive_list = self.client.get(reverse("dashboard_products") + "?active=0")
        self.assertContains(admin_inactive_list, second_prod.productcode)
        toggle_on = self.client.post(reverse("dashboard_product_toggle", args=[second_prod.pk]))
        self.assertRedirects(toggle_on, reverse("dashboard_products"))
        second_prod.refresh_from_db()
        self.assertTrue(second_prod.is_active)
        self.assertEqual(public_c.get(reverse("product_detail", args=[second_prod.slug])).status_code, 200)

        # Category is_active=0 hides category & its products from storefront until reactivated
        cat_off = self.client.post(reverse("dashboard_category_toggle", args=[self.category.pk]))
        self.assertRedirects(cat_off, reverse("dashboard_categories"))
        self.assertEqual(public_c.get(reverse("product_category_view", args=[self.category.slug])).status_code, 404)
        self.assertEqual(public_c.get(reverse("product_detail", args=[second_prod.slug])).status_code, 404)
        self.client.post(reverse("dashboard_category_toggle", args=[self.category.pk]))
        self.assertEqual(public_c.get(reverse("product_category_view", args=[self.category.slug])).status_code, 200)

        # Inactive variant cannot be added to cart
        v_gold = second_prod.variants.get(sku="KANJ2-GLD-FREE")
        v_gold.is_active = False
        v_gold.save()
        bad_var_add = public_c.post(
            reverse("add_to_cart", args=[second_prod.slug]),
            {"quantity": "1", "variant_id": str(v_gold.pk)},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(bad_var_add.status_code, 400)

        # Every admin form page with content/description fields loads CKEditor widget & assets
        rich_text_routes = [
            reverse("dashboard_product_add"),
            reverse("dashboard_product_edit", args=[second_prod.pk]),
            reverse("dashboard_category_add"),
            reverse("dashboard_subcategory_add"),
            reverse("dashboard_page_add"),
            reverse("dashboard_newsletter_add"),
        ]
        for url in rich_text_routes:
            rt_resp = self.client.get(url)
            self.assertEqual(rt_resp.status_code, 200)
            self.assertContains(rt_resp, "ckeditor/ckeditor.js")
            self.assertContains(rt_resp, 'data-type="ckeditortype"')

        # Rich HTML saved via Info Page & Newsletter renders cleanly on storefront
        rich_page_resp = self.client.post(reverse("dashboard_page_add"), {
            "title": "Care Guide",
            "slug": "care-guide",
            "sort_order": "5",
            "description": "<h2>Silk Care</h2><ul><li>Dry clean only</li></ul>",
            "is_active": "on",
        })
        self.assertRedirects(rich_page_resp, reverse("dashboard_settings"))
        self.assertContains(
            public_c.get(reverse("info_page_detail", args=["care-guide"])),
            "<h2>Silk Care</h2><ul><li>Dry clean only</li></ul>",
        )

        rich_nl_resp = self.client.post(reverse("dashboard_newsletter_add"), {
            "title": "Festive Saree Styling",
            "slug": "festive-saree-styling",
            "short_description": "<p><strong>Quick tip:</strong> Pair gold zari with deep plum.</p>",
            "textbox": "<h3>Full Guide</h3><p>Rich editorial copy.</p>",
            "status": "published",
        })
        self.assertRedirects(rich_nl_resp, reverse("dashboard_newsletters"))
        nl_obj = Newsletter.objects.get(slug="festive-saree-styling")
        self.assertContains(
            public_c.get(reverse("newsletter_detail", args=[nl_obj.pk])),
            "<h3>Full Guide</h3><p>Rich editorial copy.</p>",
        )
        home_html = public_c.get(reverse("home")).content.decode()
        self.assertIn("Quick tip:", home_html)
        self.assertNotIn("<p><strong>Quick tip:", home_html)

        # Google Tag / Ad Manager script saved in kyadmin/settings/ renders on storefront head & body
        gtm_head = '<script data-test="gtm">window.dataLayer=window.dataLayer||[];</script>'
        gtm_body = '<noscript><iframe src="https://www.googletagmanager.com/ns.html?id=GTM-TEST123"></iframe></noscript>'
        settings_post = self.client.post(reverse("dashboard_settings"), {
            "site_title": "Kaya Fashion",
            "email": "support@kaya.test",
            "contact_number": "9999999999",
            "address": "Mumbai",
            "city": "Thane",
            "google_tag_head_script": gtm_head,
            "google_tag_body_script": gtm_body,
        })
        self.assertRedirects(settings_post, reverse("dashboard_settings"))
        home_with_gtm = public_c.get(reverse("home")).content.decode()
        self.assertIn(gtm_head, home_with_gtm)
        self.assertIn(gtm_body, home_with_gtm)
        admin_home_html = self.client.get(reverse("dashboard_home")).content.decode()
        self.assertNotIn(gtm_head, admin_home_html)
