from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from django.core.validators import MaxValueValidator
from django.forms import BaseFormSet, formset_factory

from .models import Category, Product, Supplier
from .roles import ROLES
from .services import MAX_QUANTITY


class ProductForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = ["code", "name", "category", "selling_price", "opening_stock", "reorder_level", "is_active"]
        help_texts = {"opening_stock": "Initial quantity only; fixed after creation.",
                      "is_active": "Deactivate to prevent new sales and purchase entries. History is preserved."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["opening_stock"].max_value = MAX_QUANTITY
        self.fields["reorder_level"].max_value = MAX_QUANTITY
        for name in ("opening_stock", "reorder_level"):
            self.fields[name].validators.append(MaxValueValidator(MAX_QUANTITY))
            self.fields[name].widget.attrs["max"] = MAX_QUANTITY
        if self.instance.pk:
            self.fields["opening_stock"].disabled = True

    def clean_code(self):
        return self.cleaned_data["code"].strip().upper()


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ["name"]


class SupplierForm(forms.ModelForm):
    class Meta:
        model = Supplier
        fields = ["name", "phone", "address"]


class PurchaseForm(forms.Form):
    supplier = forms.ModelChoiceField(queryset=Supplier.objects.all())


class ProductChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.code} · {obj.name} | UGX {obj.selling_price:,.2f} | Stock {obj.current_stock}"


class SaleLineForm(forms.Form):
    product = ProductChoiceField(queryset=Product.objects.filter(is_active=True))
    quantity = forms.IntegerField(min_value=1, max_value=MAX_QUANTITY)


class PurchaseLineForm(SaleLineForm):
    unit_cost = forms.DecimalField(min_value=0, max_digits=14, decimal_places=2, label="Unit cost (UGX)")


class UniqueProductsFormSet(BaseFormSet):
    def clean(self):
        if any(self.errors):
            return
        seen = set()
        for form in self.forms:
            if not form.cleaned_data or form.cleaned_data.get("DELETE"):
                continue
            product = form.cleaned_data.get("product")
            if product and product.pk in seen:
                raise forms.ValidationError("Each product may appear only once. Combine its quantities.")
            if product:
                seen.add(product.pk)

    def lines(self):
        return [form.cleaned_data for form in self.forms if form.cleaned_data and not form.cleaned_data.get("DELETE")]


SaleFormSet = formset_factory(SaleLineForm, formset=UniqueProductsFormSet, extra=2, min_num=1,
                              validate_min=True, max_num=100, validate_max=True, absolute_max=100, can_delete=True)
PurchaseFormSet = formset_factory(PurchaseLineForm, formset=UniqueProductsFormSet, extra=2, min_num=1,
                                  validate_min=True, max_num=100, validate_max=True, absolute_max=100, can_delete=True)


class ReportFilterForm(forms.Form):
    start = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}), label="From date")
    end = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}), label="To date")

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("start") and cleaned.get("end") and cleaned["start"] > cleaned["end"]:
            raise forms.ValidationError("From date must be on or before to date.")
        return cleaned


class UserCreateForm(UserCreationForm):
    role = forms.ChoiceField(choices=[(role, role) for role in ROLES])

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ["username", "first_name", "last_name", "role", "password1", "password2"]


class UserEditForm(forms.ModelForm):
    role = forms.ChoiceField(choices=[(role, role) for role in ROLES])

    class Meta:
        model = User
        fields = ["first_name", "last_name", "role", "is_active"]
