from decimal import Decimal, InvalidOperation
from django import template

register = template.Library()


@register.filter
def money(value):
    try:
        return f"{Decimal(value or 0):,.2f}"
    except (InvalidOperation, TypeError, ValueError):
        return "0.00"


@register.simple_tag(takes_context=True)
def query_page(context, number, key="page"):
    query = context["request"].GET.copy()
    query[key] = number
    return query.urlencode()


@register.inclusion_tag('mis/nav_item.html', takes_context=True)
def nav_item(context, route, label, icon, section, low=False):
    """Presentation only: callers retain the existing role guards."""
    from django.urls import reverse
    request = context['request']
    current = request.resolver_match.url_name if request.resolver_match else ''
    sections = {
        'inventory': {'products', 'product_create', 'product_edit'},
        'sales': {'sales', 'receipt'},
        'purchases': {'purchases', 'purchase_create', 'purchase_detail', 'purchase_receive'},
        'suppliers': {'suppliers', 'supplier_create', 'supplier_edit'},
        'categories': {'categories', 'category_create', 'category_edit'},
        'users': {'users', 'user_create', 'user_edit', 'user_password'},
    }
    active = current in sections.get(section, {route})
    if section == 'inventory':
        active = active and ((request.GET.get('low') == '1') == low)
    return {'href': reverse(route) + ('?low=1' if low else ''), 'label': label,
            'icon': icon, 'active': active}


@register.inclusion_tag('mis/account_identity.html', takes_context=True)
def account_identity(context):
    user = context['user']
    role = ('Administrator' if user.is_superuser else 'Manager' if context['is_manager']
            else 'Cashier' if context['can_sell'] else 'Storekeeper' if context['can_inventory'] else 'Unassigned')
    same = user.username.casefold() == role.casefold()
    return {'identity': f'{role} account' if same else user.username,
            'role': role, 'show_role': not same}
