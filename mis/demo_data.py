"""Narrow, repeatable cleanup of illustrative case-study supplier labels."""
from django.core.management.base import CommandError
from django.db import transaction
from .models import Supplier

SUPPLIERS = (
    ('Nansana Stationery Wholesalers', 'Nansana trading centre'),
    ('Kampala Paper Depot', 'Kampala'),
)


@transaction.atomic
def clean_supplier_labels():
    changed = 0
    for name, location in SUPPLIERS:
        legacy = Supplier.objects.filter(name=name + ' (demo)').first()
        if legacy and Supplier.objects.filter(name=name).exclude(pk=legacy.pk).exists():
            raise CommandError(f'Both legacy and clean names exist for {name}; no records were merged.')
        supplier = legacy or Supplier.objects.filter(name=name).first()
        if not supplier:
            continue
        fields = []
        if legacy:
            supplier.name = name
            fields.append('name')
        if supplier.address == location + ' · fictional demo supplier':
            supplier.address = location
            fields.append('address')
        if fields:
            supplier.save(update_fields=fields)
            changed += 1
    return changed
