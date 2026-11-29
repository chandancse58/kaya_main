from django import forms
from ckeditor_uploader.widgets import CKEditorUploadingWidget
from orders.models import Order, Payment
from site_settings.models import Banner, WebsiteSetting, InformationPage


class OrderUpdateForm(forms.ModelForm):
    transaction_id = forms.CharField(
        required=False,
        max_length=100,
        widget=forms.TextInput(
            attrs={"class": "form-control", "placeholder": "e.g. UTR / UPI Ref / Receipt #"}
        ),
    )
    bank_details = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={"class": "form-control", "rows": 2, "placeholder": "e.g. Bank name, A/c or UPI/Cash collection note"}
        ),
    )

    class Meta:
        model = Order
        fields = [
            "order_status",
            "payment_status",
            "tracking_number",
            "courier_name",
            "notes",
        ]
        widgets = {
            "order_status": forms.Select(attrs={"class": "form-select"}),
            "payment_status": forms.Select(attrs={"class": "form-select"}),
            "tracking_number": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "e.g. AWB123456789"}
            ),
            "courier_name": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "e.g. Delhivery, BlueDart"}
            ),
            "notes": forms.Textarea(
                attrs={"class": "form-control", "rows": 3, "placeholder": "Internal or delivery notes"}
            ),
        }

    def clean_transaction_id(self):
        txn = (self.cleaned_data.get("transaction_id") or "").strip()
        if txn and self.instance and self.instance.pk:
            conflict = Payment.objects.filter(transaction_id=txn).exclude(order=self.instance).exists()
            if conflict:
                raise forms.ValidationError("This transaction ID is already linked to another order.")
        return txn


class DashboardBannerForm(forms.ModelForm):
    BANNER_TYPE_CHOICES = [
        ("home", "Home Hero Slider"),
        ("exclusive", "Exclusive Lookbook Banner"),
        ("festival", "Festival Promo Banner"),
    ]
    banner_type = forms.ChoiceField(
        choices=BANNER_TYPE_CHOICES,
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    class Meta:
        model = Banner
        fields = ["website_setting", "title", "sub_title", "banner_type", "image", "link", "order", "is_active"]
        widgets = {
            "website_setting": forms.Select(attrs={"class": "form-select"}),
            "title": forms.TextInput(attrs={"class": "form-control", "placeholder": "Banner title"}),
            "sub_title": forms.TextInput(attrs={"class": "form-control", "placeholder": "Subtitle"}),
            "image": forms.FileInput(attrs={"class": "form-control"}),
            "link": forms.URLInput(attrs={"class": "form-control", "placeholder": "https://..."}),
            "order": forms.NumberInput(attrs={"class": "form-control"}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }


class DashboardSiteSettingForm(forms.ModelForm):
    class Meta:
        model = WebsiteSetting
        fields = [
            "site_title",
            "logo",
            "favicon",
            "email",
            "contact_number",
            "address",
            "city",
            "facebook_url",
            "instagram_url",
            "youtube_url",
            "pinterest_url",
            "whatsapp_url",
            "google_tag_head_script",
            "google_tag_body_script",
        ]
        widgets = {
            "site_title": forms.TextInput(attrs={"class": "form-control"}),
            "logo": forms.FileInput(attrs={"class": "form-control"}),
            "favicon": forms.FileInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
            "contact_number": forms.TextInput(attrs={"class": "form-control"}),
            "address": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "city": forms.TextInput(attrs={"class": "form-control"}),
            "facebook_url": forms.URLInput(attrs={"class": "form-control", "placeholder": "https://facebook.com/yourpage"}),
            "instagram_url": forms.URLInput(attrs={"class": "form-control", "placeholder": "https://instagram.com/yourhandle"}),
            "youtube_url": forms.URLInput(attrs={"class": "form-control", "placeholder": "https://youtube.com/@yourchannel"}),
            "pinterest_url": forms.URLInput(attrs={"class": "form-control", "placeholder": "https://pinterest.com/yourprofile"}),
            "whatsapp_url": forms.URLInput(attrs={"class": "form-control", "placeholder": "https://wa.me/918378936303"}),
            "google_tag_head_script": forms.Textarea(
                attrs={
                    "class": "form-control font-monospace small",
                    "rows": 4,
                    "placeholder": "<!-- Google Tag Manager / Ad Manager Head Script -->\n<script>...</script>",
                }
            ),
            "google_tag_body_script": forms.Textarea(
                attrs={
                    "class": "form-control font-monospace small",
                    "rows": 3,
                    "placeholder": "<!-- Optional GTM <noscript> Body Snippet -->\n<noscript>...</noscript>",
                }
            ),
        }


class DashboardInfoPageForm(forms.ModelForm):
    class Meta:
        model = InformationPage
        fields = [
            "title",
            "slug",
            "description",
            "meta_title",
            "meta_description",
            "meta_keyword",
            "sort_order",
            "is_active",
        ]
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "slug": forms.TextInput(attrs={"class": "form-control"}),
            "description": CKEditorUploadingWidget(config_name="default"),
            "meta_title": forms.TextInput(attrs={"class": "form-control"}),
            "meta_description": forms.TextInput(attrs={"class": "form-control"}),
            "meta_keyword": forms.TextInput(attrs={"class": "form-control"}),
            "sort_order": forms.NumberInput(attrs={"class": "form-control"}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }
