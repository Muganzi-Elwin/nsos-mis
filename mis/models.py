from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Round
from django.utils import timezone


MONEY = {"max_digits": 14, "decimal_places": 2, "validators": [MinValueValidator(Decimal("0"))]}


class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name


class Product(models.Model):
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="products")
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=160, db_index=True)
    selling_price = models.DecimalField(**MONEY)
    opening_stock = models.PositiveIntegerField(default=0)
    current_stock = models.PositiveIntegerField(default=0, editable=False)
    reorder_level = models.PositiveIntegerField(default=5)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name", "pk"]
        constraints = [
            models.CheckConstraint(condition=Q(selling_price__gte=0), name="product_nonnegative_price"),
            models.CheckConstraint(condition=Q(current_stock__gte=0), name="product_nonnegative_stock"),
        ]

    def save(self, *args, **kwargs):
        if self._state.adding:
            self.current_stock = self.opening_stock
        else:
            original = type(self).objects.get(pk=self.pk)
            if self.opening_stock != original.opening_stock or self.current_stock != original.current_stock:
                raise ValidationError("Stock is maintained by purchase receipts and sales only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.purchase_items.exists() or self.sale_items.exists():
            raise ValidationError("Products with transaction history must be deactivated.")
        return super().delete(*args, **kwargs)

    def __str__(self):
        return f"{self.code} — {self.name}"


class Supplier(models.Model):
    name = models.CharField(max_length=160, unique=True)
    phone = models.CharField(max_length=30, blank=True)
    address = models.CharField(max_length=240, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Purchase(models.Model):
    class Status(models.TextChoices):
        RECORDED = "recorded", "Recorded"
        RECEIVED = "received", "Received"

    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="purchases")
    creator = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="purchases")
    date = models.DateTimeField(default=timezone.now, db_index=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.RECORDED)
    received_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["-date", "-pk"]
        permissions = [("receive_purchase", "Can confirm full purchase receipt")]
        constraints = [models.CheckConstraint(
            condition=(Q(status="recorded", received_at__isnull=True) | Q(status="received", received_at__isnull=False)),
            name="purchase_receipt_status_matches_time",
        )]

    @property
    def total_amount(self):
        return sum((item.quantity * item.unit_cost for item in self.items.all()), Decimal("0.00"))

    def save(self, *args, **kwargs):
        if not self._state.adding:
            original = type(self).objects.get(pk=self.pk)
            if original.status == self.Status.RECEIVED or self.status != original.status or self.received_at != original.received_at:
                raise ValidationError("Use the receipt service; received purchases cannot be edited.")
        elif self.status != self.Status.RECORDED or self.received_at:
            raise ValidationError("New purchases must be recorded before receipt.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if type(self).objects.get(pk=self.pk).status == self.Status.RECEIVED:
            raise ValidationError("Received purchases cannot be deleted.")
        return super().delete(*args, **kwargs)


class PurchaseItem(models.Model):
    purchase = models.ForeignKey(Purchase, on_delete=models.PROTECT, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="purchase_items")
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    unit_cost = models.DecimalField(**MONEY)

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(fields=["purchase", "product"], name="unique_purchase_product"),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="purchase_item_positive_quantity"),
            models.CheckConstraint(condition=Q(unit_cost__gte=0), name="purchase_item_nonnegative_cost"),
        ]

    @property
    def line_total(self):
        return self.quantity * self.unit_cost

    def save(self, *args, **kwargs):
        parent_ids = [self.purchase_id]
        if self.pk:
            parent_ids += list(type(self).objects.filter(pk=self.pk).values_list("purchase_id", flat=True))
        if Purchase.objects.filter(pk__in=parent_ids, status=Purchase.Status.RECEIVED).exists():
            raise ValidationError("Received purchase items cannot be edited.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if Purchase.objects.filter(pk=self.purchase_id, status=Purchase.Status.RECEIVED).exists():
            raise ValidationError("Received purchase items cannot be deleted.")
        return super().delete(*args, **kwargs)


class Sale(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="sales")
    date = models.DateTimeField(default=timezone.now, db_index=True)
    total_amount = models.DecimalField(**MONEY)

    class Meta:
        ordering = ["-date", "-pk"]
        permissions = [("view_reports", "Can view management dashboard and reports")]
        constraints = [models.CheckConstraint(condition=Q(total_amount__gte=0), name="sale_nonnegative_total")]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Completed sales cannot be edited.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Completed sales cannot be deleted.")


class SaleItem(models.Model):
    sale = models.ForeignKey(Sale, on_delete=models.PROTECT, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="sale_items")
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    unit_price = models.DecimalField(**MONEY)
    line_total = models.DecimalField(**MONEY)

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(fields=["sale", "product"], name="unique_sale_product"),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="sale_item_positive_quantity"),
            models.CheckConstraint(condition=Q(unit_price__gte=0), name="sale_item_nonnegative_price"),
            # SQLite NUMERIC arithmetic can represent 3 * 0.10 as 0.30000000000000004.
            # Compare at currency precision; Python calculations remain Decimal.
            models.CheckConstraint(condition=Q(line_total=Round(models.F("quantity") * models.F("unit_price"), 2)), name="sale_item_correct_total"),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Completed sale items cannot be edited.")
        self.line_total = self.quantity * self.unit_price
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Completed sale items cannot be deleted.")
