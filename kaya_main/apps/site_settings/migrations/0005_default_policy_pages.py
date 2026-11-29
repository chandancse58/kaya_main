from django.db import migrations


POLICY_PAGES = [
    {
        "title": "Return Policy",
        "slug": "return-policy",
        "sort_order": 10,
        "meta_title": "Return & Exchange Policy | Kaya Fashion",
        "meta_description": "Learn about Kaya Fashion's 7-day return and exchange eligibility, damaged-item reporting, and refund timelines.",
        "meta_keyword": "return policy, exchange policy, refund, kaya fashion",
        "description": """
<h2>1. 7-Day Easy Return &amp; Exchange Window</h2>
<p>At Kaya Fashion, every saree is inspected before dispatch. If your order does not meet expectations or arrives with a manufacturing defect, you may request a return or exchange within <strong>7 days of delivery</strong>.</p>

<h2>2. Eligibility Criteria</h2>
<ul>
    <li>The saree must be unused, unwashed, unaltered, and free of perfume or makeup marks.</li>
    <li>Original price tags, fold packaging, and invoice must remain intact.</li>
    <li>Returns for damaged, defective, or incorrect items require an unboxing video or clear photographs shared within 48 hours of delivery.</li>
</ul>

<h2>3. Non-Returnable Items</h2>
<ul>
    <li>Custom-stitched blouses, fall/pico altered sarees, and final-sale clearance pieces are non-returnable unless received damaged.</li>
</ul>

<h2>4. How to Initiate a Return</h2>
<p>Visit <strong>My Account &rarr; Track Orders</strong> or email our support team with your order number and reason for return. Reverse pickup is arranged within 2&ndash;3 business days in serviceable pin codes.</p>

<h2>5. Refund Timeline</h2>
<p>Once the returned saree passes quality inspection, refunds for prepaid Razorpay/UPI/Card orders are processed to the original payment method within <strong>5&ndash;7 business days</strong>. For Cash on Delivery orders, refunds are issued via bank transfer or store credit.</p>
""".strip(),
    },
    {
        "title": "Shipping Policy",
        "slug": "shipping-policy",
        "sort_order": 20,
        "meta_title": "Shipping & Delivery Policy | Kaya Fashion",
        "meta_description": "Pan-India shipping timelines, order dispatch, tracking details, and Cash on Delivery coverage at Kaya Fashion.",
        "meta_keyword": "shipping policy, delivery time, order tracking, kaya fashion",
        "description": """
<h2>1. Order Processing &amp; Dispatch</h2>
<p>All confirmed orders are carefully steamed, quality-checked, and dispatched within <strong>24&ndash;48 business hours</strong> (excluding Sundays and public holidays).</p>

<h2>2. Delivery Timelines Across India</h2>
<ul>
    <li><strong>Mumbai, Thane &amp; Metro Cities:</strong> 2&ndash;4 business days after dispatch.</li>
    <li><strong>Rest of India:</strong> 4&ndash;7 business days depending on courier serviceability.</li>
    <li>During festive seasons or promotional sales, delivery may take an extra 1&ndash;2 business days.</li>
</ul>

<h2>3. Shipping Charges</h2>
<p>Standard Pan-India shipping is offered on eligible orders, and any applicable shipping fee is clearly calculated and displayed on the Cart and Checkout pages prior to payment.</p>

<h2>4. Order Tracking</h2>
<p>Once shipped, your tracking details are available under <strong>My Account &rarr; Track Orders</strong> as well as via email or SMS updates on your registered contact details.</p>

<h2>5. Delivery Attempts</h2>
<p>Our courier partners make up to 3 delivery attempts. Please ensure a reachable mobile number and complete shipping address at checkout to avoid delays.</p>
""".strip(),
    },
    {
        "title": "Privacy Policy",
        "slug": "privacy-policy",
        "sort_order": 30,
        "meta_title": "Privacy Policy | Kaya Fashion",
        "meta_description": "How Kaya Fashion collects, uses, and protects your personal details, mobile OTP login data, and payment security.",
        "meta_keyword": "privacy policy, data protection, security, kaya fashion",
        "description": """
<h2>1. Information We Collect</h2>
<p>When you browse Kaya Fashion, sign in via Mobile OTP, or place an order, we collect only the details necessary to serve you: your name, mobile number, email address, delivery/billing address, and order history.</p>

<h2>2. How We Use Your Information</h2>
<ul>
    <li>To verify your account securely via one-time password (OTP) and pre-fill your saved checkout addresses.</li>
    <li>To process orders, issue tax invoices, coordinate courier delivery, and handle returns or support requests.</li>
    <li>To share festive collections and offers only if you subscribe to our newsletter.</li>
</ul>

<h2>3. Payment Security</h2>
<p>All online payments are processed securely through <strong>Razorpay</strong> using encrypted payment gateways. Kaya Fashion never stores your full card number, CVV, or UPI PIN on its servers.</p>

<h2>4. Data Sharing &amp; Protection</h2>
<p>We do not sell or rent your personal information to third parties. Information is shared strictly with trusted logistics and payment partners solely to fulfill your order.</p>

<h2>5. Contact for Privacy Requests</h2>
<p>You may request updates or deletion of your account information anytime by reaching out through our <strong>Contact Us</strong> page.</p>
""".strip(),
    },
    {
        "title": "Terms of Service",
        "slug": "terms-of-service",
        "sort_order": 40,
        "meta_title": "Terms of Service | Kaya Fashion",
        "meta_description": "Terms and conditions governing purchases, pricing, product representation, and usage of Kaya Fashion.",
        "meta_keyword": "terms of service, terms and conditions, kaya fashion",
        "description": """
<h2>1. Acceptance of Terms</h2>
<p>By accessing or placing an order on <strong>Kaya Fashion</strong>, you agree to comply with these Terms of Service and all applicable store policies.</p>

<h2>2. Products &amp; Craftsmanship</h2>
<p>Our Banarasi, silk, georgette, and designer sarees are crafted with care. Slight variations in weave, zari texture, or screen color appearance due to photography lighting and display settings are natural hallmarks of ethnic textiles.</p>

<h2>3. Pricing, Offers &amp; Payments</h2>
<ul>
    <li>All prices are listed in Indian Rupees (INR) and are inclusive of applicable taxes unless stated otherwise.</li>
    <li>Promotional coupon codes apply only during their active validity window and minimum order threshold.</li>
    <li>We accept Razorpay (UPI, Cards, Netbanking) and Cash on Delivery (COD) for eligible orders.</li>
</ul>

<h2>4. Cancellations</h2>
<p>Orders can be cancelled prior to dispatch by contacting our support team with your order number. Once dispatched, cancellations are handled under our Return Policy.</p>

<h2>5. Limitation of Liability &amp; Governing Law</h2>
<p>Kaya Fashion shall not be liable for indirect delays caused by force majeure or courier disruptions. All disputes are subject to the jurisdiction of courts in Maharashtra, India.</p>
""".strip(),
    },
]


def create_policy_pages(apps, schema_editor):
    InformationPage = apps.get_model("site_settings", "InformationPage")
    for data in POLICY_PAGES:
        InformationPage.objects.get_or_create(
            slug=data["slug"],
            defaults={
                "title": data["title"],
                "description": data["description"],
                "meta_title": data["meta_title"],
                "meta_description": data["meta_description"],
                "meta_keyword": data["meta_keyword"],
                "sort_order": data["sort_order"],
                "is_active": True,
            },
        )


def remove_policy_pages(apps, schema_editor):
    InformationPage = apps.get_model("site_settings", "InformationPage")
    InformationPage.objects.filter(slug__in=[p["slug"] for p in POLICY_PAGES]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("site_settings", "0004_banner_banner_type_alter_informationpage_description"),
    ]

    operations = [
        migrations.RunPython(create_policy_pages, remove_policy_pages),
    ]
