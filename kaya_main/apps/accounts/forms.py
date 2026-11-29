from django import forms
from django.contrib.auth.password_validation import validate_password
from .models import Customer, Address


class CustomerRegistrationForm(forms.ModelForm):
    name = forms.CharField(max_length=150, required=True, label="Full Name")
    username = forms.CharField(max_length=150, required=True)
    email = forms.EmailField(required=True)
    mobile = forms.CharField(max_length=10, required=True)

    password = forms.CharField(widget=forms.PasswordInput(), validators=[validate_password])
    confirm_password = forms.CharField(widget=forms.PasswordInput(), label="Confirm Password")

    address = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}), label="Address")
    state = forms.CharField(max_length=100)
    city = forms.CharField(max_length=100)
    pincode = forms.CharField(max_length=6)

    class Meta:
        model = Customer
        fields = ["name", "username", "email", "mobile"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"

    def clean_email(self):
        email = self.cleaned_data.get("email", "").strip().lower()
        if Customer.objects.filter(email=email).exists():
            raise forms.ValidationError("A user with this email already exists.")
        return email

    def clean_mobile(self):
        mobile = self.cleaned_data.get("mobile", "").strip()
        if not mobile.isdigit() or len(mobile) != 10 or mobile[0] not in "6789":
            raise forms.ValidationError("Enter a valid 10-digit Indian mobile number.")
        if Customer.objects.filter(mobile=mobile).exists():
            raise forms.ValidationError("An account with this mobile number already exists.")
        return mobile

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get("password")
        confirm_password = cleaned_data.get("confirm_password")

        if password and confirm_password and password != confirm_password:
            self.add_error("confirm_password", "Passwords do not match.")
        return cleaned_data

    def save(self, commit=True):
        customer = super().save(commit=False)
        full_name = self.cleaned_data["name"].strip()
        parts = full_name.split(None, 1)
        customer.first_name = parts[0]
        customer.last_name = parts[1] if len(parts) > 1 else ""
        customer.set_password(self.cleaned_data["password"])

        if commit:
            customer.save()
            Address.objects.create(
                customer=customer,
                address_line=self.cleaned_data["address"],
                state=self.cleaned_data["state"],
                city=self.cleaned_data["city"],
                pincode=self.cleaned_data["pincode"],
                is_default=True,
            )
        return customer


class CustomerProfileForm(forms.ModelForm):
    class Meta:
        model = Customer
        fields = ["first_name", "last_name", "email"]
        widgets = {
            "first_name": forms.TextInput(attrs={"class": "form-control", "placeholder": "First Name"}),
            "last_name": forms.TextInput(attrs={"class": "form-control", "placeholder": "Last Name"}),
            "email": forms.EmailInput(attrs={"class": "form-control", "placeholder": "Email Address"}),
        }


class CustomerAddressForm(forms.ModelForm):
    class Meta:
        model = Address
        fields = ["address_line", "city", "state", "pincode", "is_default"]
        widgets = {
            "address_line": forms.Textarea(attrs={"class": "form-control", "rows": 2, "placeholder": "House/Flat No, Street, Landmark"}),
            "city": forms.TextInput(attrs={"class": "form-control", "placeholder": "City"}),
            "state": forms.TextInput(attrs={"class": "form-control", "placeholder": "State"}),
            "pincode": forms.TextInput(attrs={"class": "form-control", "maxlength": "6", "pattern": "[0-9]{6}", "placeholder": "6-digit PIN code"}),
            "is_default": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }
