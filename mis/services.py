"""Atomic stock workflows. All stock mutations belong here, never in views/forms."""
from decimal import Decimal, InvalidOperation
from functools import wraps

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import OperationalError, transaction
from django.db.models import F
from django.utils import timezone

from .models import Product, Purchase, PurchaseItem, Sale, SaleItem
from .roles import is_manager

MAX_MONEY = Decimal("999999999999.99")
MAX_QUANTITY = 2147483647


def stock_transaction(func):
    @wraps(func)
    def wrapped(*args, **kwargs):
        try:
            # SQLite BEGIN IMMEDIATE obtains its write lock before any stock read.
            with transaction.atomic():
                return func(*args, **kwargs)
        except OperationalError as exc:
            if "locked" in str(exc).lower() or "busy" in str(exc).lower():
                raise ValidationError("Inventory is busy. No changes were saved; please try again.") from exc
            raise
    return wrapped


def authorize(user, permission, manager=False):
    allowed = is_manager(user) if manager else (is_manager(user) or user.groups.filter(name="Cashier").exists())
    if not user.is_active or not allowed or not user.has_perm(permission):
        raise PermissionDenied


def normalize_lines(lines, purchase=False):
    if not lines or len(lines) > 100:
        raise ValidationError("Enter between 1 and 100 product lines.")
    result, seen = [], set()
    for line in lines:
        product_id = getattr(line.get("product"), "pk", line.get("product"))
        quantity = line.get("quantity")
        if not isinstance(product_id, int) or isinstance(product_id, bool):
            raise ValidationError("Choose a valid product.")
        if product_id in seen:
            raise ValidationError("Each product may appear only once. Combine its quantities.")
        seen.add(product_id)
        if isinstance(quantity, bool) or not isinstance(quantity, int) or not 1 <= quantity <= MAX_QUANTITY:
            raise ValidationError("Quantities must be positive whole numbers within the supported range.")
        cost = None
        if purchase:
            raw = line.get("unit_cost")
            if isinstance(raw, (float, bool)):
                raise ValidationError("Use a decimal monetary amount.")
            try:
                cost = Decimal(raw)
                if not cost.is_finite() or cost < 0 or cost > MAX_MONEY or cost != cost.quantize(Decimal("0.01")):
                    raise ValueError
            except (InvalidOperation, ValueError, TypeError):
                raise ValidationError("Unit cost must be nonnegative with at most two decimal places.")
            if quantity * cost > MAX_MONEY:
                raise ValidationError("Line amount exceeds the supported currency limit.")
        result.append((product_id, quantity, cost))
    return result


@stock_transaction
def record_purchase(*, user, supplier, lines):
    authorize(user, "mis.add_purchase", manager=True)
    lines = normalize_lines(lines, purchase=True)
    products = Product.objects.in_bulk([line[0] for line in lines])
    if any(pid not in products or not products[pid].is_active for pid, _, _ in lines):
        raise ValidationError("Purchases require active products.")
    if sum((qty * cost for _, qty, cost in lines), Decimal("0.00")) > MAX_MONEY:
        raise ValidationError("Purchase total exceeds the supported currency limit.")
    purchase = Purchase.objects.create(supplier=supplier, creator=user)
    for pid, qty, cost in lines:
        PurchaseItem.objects.create(purchase=purchase, product=products[pid], quantity=qty, unit_cost=cost)
    return purchase


@stock_transaction
def receive_purchase(*, user, purchase_id):
    authorize(user, "mis.receive_purchase", manager=True)
    purchase = Purchase.objects.get(pk=purchase_id)
    if purchase.status != Purchase.Status.RECORDED:
        raise ValidationError("This purchase has already been received. Stock was not changed.")
    items = list(purchase.items.all())
    if not items:
        raise ValidationError("An empty purchase cannot be received.")
    changed = Purchase.objects.filter(pk=purchase.pk, status=Purchase.Status.RECORDED).update(
        status=Purchase.Status.RECEIVED, received_at=timezone.now())
    if changed != 1:
        raise ValidationError("This purchase has already been received.")
    for item in items:
        changed = Product.objects.filter(pk=item.product_id, current_stock__lte=MAX_QUANTITY - item.quantity).update(
            current_stock=F("current_stock") + item.quantity)
        if changed != 1:
            raise ValidationError("Receipt would exceed the supported stock limit.")
    purchase.refresh_from_db()
    return purchase


@stock_transaction
def complete_sale(*, user, lines):
    authorize(user, "mis.add_sale")
    lines = normalize_lines(lines)
    products = Product.objects.in_bulk([line[0] for line in lines])
    total, items = Decimal("0.00"), []
    for pid, quantity, _ in lines:
        product = products.get(pid)
        if product is None or not product.is_active:
            raise ValidationError("Sales require active products.")
        line_total = product.selling_price * quantity
        total += line_total
        if total > MAX_MONEY:
            raise ValidationError("Sale total exceeds the supported currency limit.")
        # Conditional UPDATE protects against stale reads even beyond SQLite's lock.
        changed = Product.objects.filter(pk=pid, is_active=True, current_stock__gte=quantity).update(
            current_stock=F("current_stock") - quantity)
        if changed != 1:
            raise ValidationError(f"Insufficient stock for {product.name}. Refresh inventory and try again.")
        items.append((product, quantity, product.selling_price, line_total))
    sale = Sale.objects.create(user=user, total_amount=total)
    for product, quantity, price, line_total in items:
        SaleItem.objects.create(sale=sale, product=product, quantity=quantity, unit_price=price, line_total=line_total)
    return sale
