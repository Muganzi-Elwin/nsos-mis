from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.models import Group, User
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .forms import (CategoryForm, ProductForm, PurchaseForm, PurchaseFormSet, ReportFilterForm,
                    SaleFormSet, SupplierForm, UserCreateForm, UserEditForm)
from .models import Category, Product, Purchase, PurchaseItem, Sale, SaleItem, Supplier
from .roles import ROLES, is_manager, require_access
from .services import complete_sale, receive_purchase, record_purchase

def manager_access(permission):
    return require_access(permission, ("Manager",))


def page(request, queryset, size=25):
    return Paginator(queryset, size).get_page(request.GET.get("page"))


def error_message(request, error):
    for message in error.messages:
        messages.error(request, message)


@login_required
def home(request):
    if is_manager(request.user):
        return redirect("dashboard")
    if request.user.groups.filter(name__in=ROLES).exists():
        return redirect("products")
    raise PermissionDenied


@require_access("mis.view_product", ROLES)
def products(request):
    products = Product.objects.select_related("category")
    query = request.GET.get("q", "").strip()
    if query:
        products = products.filter(Q(code__icontains=query) | Q(name__icontains=query) | Q(category__name__icontains=query))
    category = request.GET.get("category", "")
    if category.isdigit():
        products = products.filter(category_id=int(category))
    status = request.GET.get("status", "active")
    if status == "inactive":
        products = products.filter(is_active=False)
    elif status != "all":
        products = products.filter(is_active=True)
    low = request.GET.get("low") == "1"
    if low:
        products = products.filter(current_stock__lte=F("reorder_level"))
    return render(request, "mis/products.html", {"page_obj": page(request, products), "query": query,
        "categories": Category.objects.all(), "selected_category": category, "status": status, "low": low})


@manager_access("mis.add_product")
@require_http_methods(["GET", "POST"])
def product_create(request):
    form = ProductForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Product added with its opening stock.")
        return redirect("products")
    return render(request, "mis/form.html", {"form": form, "title": "Add product", "back_url": "products"})


@manager_access("mis.change_product")
@require_http_methods(["GET", "POST"])
def product_edit(request, pk):
    # Acquire SQLite's write lock before reading a model whose stock can change.
    with transaction.atomic():
        product = get_object_or_404(Product, pk=pk)
        form = ProductForm(request.POST or None, instance=product)
        if request.method == "POST" and form.is_valid():
            form.save()
            messages.success(request, "Product updated. Stock is managed by transactions.")
            return redirect("products")
    return render(request, "mis/form.html", {"form": form, "title": f"Edit {product.code}", "back_url": "products"})


@manager_access("mis.view_category")
def categories(request):
    return render(request, "mis/reference_list.html", {"title": "Categories", "page_obj": page(request, Category.objects.all()),
        "create_url": "category_create", "edit_url": "category_edit"})


def reference_form(request, model, form_class, title, back_url, pk=None):
    obj = get_object_or_404(model, pk=pk) if pk else None
    form = form_class(request.POST or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"{title} saved.")
        return redirect(back_url)
    return render(request, "mis/form.html", {"form": form, "title": title, "back_url": back_url})


@manager_access("mis.add_category")
@require_http_methods(["GET", "POST"])
def category_create(request):
    return reference_form(request, Category, CategoryForm, "Add category", "categories")


@manager_access("mis.change_category")
@require_http_methods(["GET", "POST"])
def category_edit(request, pk):
    return reference_form(request, Category, CategoryForm, "Edit category", "categories", pk)


@manager_access("mis.view_supplier")
def suppliers(request):
    return render(request, "mis/reference_list.html", {"title": "Suppliers", "page_obj": page(request, Supplier.objects.all()),
        "create_url": "supplier_create", "edit_url": "supplier_edit", "suppliers": True})


@manager_access("mis.add_supplier")
@require_http_methods(["GET", "POST"])
def supplier_create(request):
    return reference_form(request, Supplier, SupplierForm, "Add supplier", "suppliers")


@manager_access("mis.change_supplier")
@require_http_methods(["GET", "POST"])
def supplier_edit(request, pk):
    return reference_form(request, Supplier, SupplierForm, "Edit supplier", "suppliers", pk)


@manager_access("mis.view_purchase")
def purchases(request):
    return render(request, "mis/purchases.html", {"page_obj": page(request, Purchase.objects.select_related("supplier", "creator").prefetch_related("items"))})


@manager_access("mis.add_purchase")
@require_http_methods(["GET", "POST"])
def purchase_create(request):
    form = PurchaseForm(request.POST or None)
    formset = PurchaseFormSet(request.POST or None, prefix="items")
    if request.method == "POST":
        header_valid, lines_valid = form.is_valid(), formset.is_valid()
        if header_valid and lines_valid:
            try:
                purchase = record_purchase(user=request.user, supplier=form.cleaned_data["supplier"], lines=formset.lines())
            except ValidationError as error:
                error_message(request, error)
            else:
                messages.success(request, "Purchase recorded. Stock changes only after full receipt confirmation.")
                return redirect("purchase_detail", pk=purchase.pk)
    return render(request, "mis/transaction_form.html", {"form": form, "formset": formset, "purchase": True,
        "title": "Record purchase", "back_url": "purchases"})


@manager_access("mis.view_purchase")
@require_GET
def purchase_detail(request, pk):
    purchase = get_object_or_404(Purchase.objects.select_related("supplier", "creator").prefetch_related("items__product"), pk=pk)
    return render(request, "mis/purchase_detail.html", {"purchase": purchase})


@manager_access("mis.receive_purchase")
@require_POST
def purchase_receive(request, pk):
    get_object_or_404(Purchase, pk=pk)
    try:
        receive_purchase(user=request.user, purchase_id=pk)
    except ValidationError as error:
        error_message(request, error)
    else:
        messages.success(request, "Full receipt confirmed. Inventory has been increased once.")
    return redirect("purchase_detail", pk=pk)


@require_access("mis.add_sale", ("Manager", "Cashier"))
@require_http_methods(["GET", "POST"])
def sale_create(request):
    formset = SaleFormSet(request.POST or None, prefix="items")
    if request.method == "POST" and formset.is_valid():
        try:
            sale = complete_sale(user=request.user, lines=formset.lines())
        except ValidationError as error:
            error_message(request, error)
        else:
            messages.success(request, "Sale completed and inventory updated.")
            return redirect("receipt", pk=sale.pk)
    # Display-only catalog. The service still reloads prices and validates stock.
    catalog = [{"id": str(p.pk), "name": p.name, "code": p.code,
                "price": str(p.selling_price), "stock": p.current_stock}
               for p in Product.objects.filter(is_active=True)]
    initial_items = []
    if formset.is_bound:
        for form in formset:
            if form["DELETE"].value():
                continue
            product_id, quantity = form["product"].value(), form["quantity"].value()
            if product_id or quantity:
                initial_items.append({"id": str(product_id or ""), "quantity": str(quantity or "")})
    return render(request, "mis/sale_form.html", {"formset": formset,
        "catalog": catalog, "initial_items": initial_items})


def visible_sales(user):
    sales = Sale.objects.select_related("user")
    return sales if is_manager(user) else sales.filter(user=user)


@require_access("mis.view_sale", ("Manager", "Cashier"))
def sales(request):
    return render(request, "mis/sales.html", {"page_obj": page(request, visible_sales(request.user))})


@require_access("mis.view_sale", ("Manager", "Cashier"))
@require_GET
def receipt(request, pk):
    sale = get_object_or_404(visible_sales(request.user).prefetch_related("items__product"), pk=pk)
    return render(request, "mis/receipt.html", {"sale": sale})


@manager_access("mis.view_reports")
def dashboard(request):
    today = timezone.localdate()
    active = Product.objects.filter(is_active=True)
    low = active.filter(current_stock__lte=F("reorder_level"))
    daily = Sale.objects.filter(date__date=today).aggregate(total=Sum("total_amount"), count=Count("pk"))
    inventory = Product.objects.aggregate(units=Sum("current_stock"), value=Sum(ExpressionWrapper(
        F("current_stock") * F("selling_price"), output_field=DecimalField(max_digits=24, decimal_places=2))))
    return render(request, "mis/dashboard.html", {"today": today, "daily_total": daily["total"] or Decimal("0.00"),
        "daily_count": daily["count"], "product_count": active.count(), "inventory": inventory,
        "low_count": low.count(), "low_products": low.select_related("category")[:8],
        "recent_sales": Sale.objects.select_related("user")[:5],
        "pending_count": Purchase.objects.filter(status=Purchase.Status.RECORDED).count()})


@manager_access("mis.view_reports")
def reports(request):
    form = ReportFilterForm(request.GET)
    sales = Sale.objects.select_related("user")
    purchases = Purchase.objects.select_related("supplier", "creator").prefetch_related("items")
    valid = form.is_valid()
    if valid:
        for field, lookup in [("start", "date__date__gte"), ("end", "date__date__lte")]:
            if form.cleaned_data.get(field):
                sales = sales.filter(**{lookup: form.cleaned_data[field]})
                purchases = purchases.filter(**{lookup: form.cleaned_data[field]})
    else:
        sales, purchases = sales.none(), purchases.none()
    sale_items = SaleItem.objects.filter(sale__in=sales)
    best = sale_items.values("product__code", "product__name").annotate(units=Sum("quantity"), revenue=Sum("line_total")).order_by("-units", "product__code")[:20]
    costs = PurchaseItem.objects.filter(purchase__in=purchases)
    cost_expression = ExpressionWrapper(F("quantity") * F("unit_cost"), output_field=DecimalField(max_digits=24, decimal_places=2))
    stats = sales.aggregate(total=Sum("total_amount"), count=Count("pk"))
    return render(request, "mis/reports.html", {"form": form, "valid": valid,
        "sales_page": Paginator(sales, 25).get_page(request.GET.get("sales_page")),
        "purchases_page": Paginator(purchases, 25).get_page(request.GET.get("purchases_page")),
        "best_sellers": best, "sales_total": stats["total"] or Decimal("0.00"), "sales_count": stats["count"],
        "purchase_total": costs.aggregate(total=Sum(cost_expression))["total"] or Decimal("0.00"),
        "received_total": costs.filter(purchase__status=Purchase.Status.RECEIVED).aggregate(total=Sum(cost_expression))["total"] or Decimal("0.00")})


@manager_access("auth.view_user")
def users(request):
    return render(request, "mis/users.html", {"page_obj": page(request, User.objects.prefetch_related("groups").order_by("username"))})


@manager_access("auth.add_user")
@require_http_methods(["GET", "POST"])
def user_create(request):
    form = UserCreateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            user = form.save()
            user.groups.set([Group.objects.get(name=form.cleaned_data["role"])])
        messages.success(request, "User created.")
        return redirect("users")
    return render(request, "mis/form.html", {"form": form, "title": "Add user", "back_url": "users"})


@manager_access("auth.change_user")
@require_http_methods(["GET", "POST"])
def user_edit(request, pk):
    with transaction.atomic():
        user = get_object_or_404(User, pk=pk)
        if user.is_superuser:
            raise PermissionDenied("Superusers are maintained through trusted local administration.")
        role = user.groups.filter(name__in=ROLES).values_list("name", flat=True).first()
        form = UserEditForm(request.POST or None, instance=user, initial={"role": role})
        if request.method == "POST" and form.is_valid():
            removing_manager = not form.cleaned_data["is_active"] or form.cleaned_data["role"] != "Manager"
            if user.pk == request.user.pk and removing_manager:
                form.add_error(None, "You cannot deactivate or demote your own account.")
            elif role == "Manager" and removing_manager and not User.objects.filter(is_active=True, groups__name="Manager").exclude(pk=user.pk).exists():
                form.add_error(None, "Keep at least one active manager.")
            else:
                form.save()
                user.groups.set([Group.objects.get(name=form.cleaned_data["role"])])
                messages.success(request, "User updated.")
                return redirect("users")
    return render(request, "mis/form.html", {"form": form, "title": f"Edit user: {user.username}", "back_url": "users"})


@manager_access("auth.change_user")
@require_http_methods(["GET", "POST"])
def user_password(request, pk):
    user = get_object_or_404(User, pk=pk)
    if user.is_superuser:
        raise PermissionDenied
    form = SetPasswordForm(user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        if user.pk == request.user.pk:
            from django.contrib.auth import update_session_auth_hash
            update_session_auth_hash(request, user)
        messages.success(request, "Password changed securely.")
        return redirect("users")
    return render(request, "mis/form.html", {"form": form, "title": f"Set password: {user.username}", "back_url": "users"})
