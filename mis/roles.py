from functools import wraps

from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import PermissionDenied

ROLES = ("Manager", "Cashier", "Storekeeper")
ROLE_PERMISSIONS = {
    "Manager": {
        "view_category", "add_category", "change_category", "view_product", "add_product", "change_product",
        "view_supplier", "add_supplier", "change_supplier", "view_purchase", "add_purchase", "receive_purchase",
        "view_sale", "add_sale", "view_reports", "view_user", "add_user", "change_user",
    },
    "Cashier": {"view_product", "view_sale", "add_sale"},
    "Storekeeper": {"view_product"},
}


def provision_roles(sender=None, **kwargs):
    for role, codes in ROLE_PERMISSIONS.items():
        group, _ = Group.objects.get_or_create(name=role)
        group.permissions.set(Permission.objects.filter(content_type__app_label__in=["mis", "auth"], codename__in=codes))


def is_manager(user):
    return user.is_active and (user.is_superuser or user.groups.filter(name="Manager").exists())


def require_access(permission, roles):
    def decorator(view):
        @login_required
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if not request.user.is_superuser and not request.user.groups.filter(name__in=roles).exists():
                raise PermissionDenied
            if not request.user.has_perm(permission):
                raise PermissionDenied
            return view(request, *args, **kwargs)
        return wrapped
    return decorator


def navigation(request):
    user = request.user
    names = set(user.groups.values_list("name", flat=True)) if user.is_authenticated else set()
    manager = user.is_authenticated and (user.is_superuser or "Manager" in names)
    return {"is_manager": manager, "can_sell": manager or "Cashier" in names,
            "can_inventory": manager or bool(names & set(ROLES))}
