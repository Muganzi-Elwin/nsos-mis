"""Populate a fresh database with illustrative records and safe repeat handling."""
import os
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from mis.demo_data import clean_supplier_labels
from mis.models import Category, Product, Purchase, Sale, Supplier
from mis.roles import provision_roles
from mis.services import complete_sale, receive_purchase, record_purchase

DEMO_USERS = {"manager": "Manager", "cashier": "Cashier", "storekeeper": "Storekeeper"}


class Command(BaseCommand):
    help = "Seed illustrative NSOS records into a fresh database without replacing existing data."

    def add_arguments(self, parser):
        parser.add_argument("--date", type=str, help="Base demo date YYYY-MM-DD (default: Kampala today).")

    @transaction.atomic
    def handle(self, *args, **options):
        try:
            base_date = datetime.strptime(options["date"], "%Y-%m-%d").date() if options["date"] else timezone.localdate()
        except ValueError as exc:
            raise CommandError("Use --date YYYY-MM-DD.") from exc
        existing_users = list(User.objects.filter(username__in=DEMO_USERS).values_list("username", flat=True))
        existing = len(existing_users)
        has_business_data = any(model.objects.exists() for model in (Category, Product, Supplier, Purchase, Sale))
        if has_business_data and existing == len(DEMO_USERS):
            changed = clean_supplier_labels()
            self.stdout.write(f"Demo accounts already exist; cleaned {changed} legacy supplier labels. Transactions and passwords unchanged.")
            return
        if existing and existing != len(DEMO_USERS):
            raise CommandError("Demo seeding found only some demo usernames. Existing data was preserved.")
        if has_business_data:
            raise CommandError("Demo seeding requires a fresh business database and unused demo usernames. Existing data was preserved.")
        provision_roles()
        if existing:
            for username, role in DEMO_USERS.items():
                if not User.objects.get(username=username).groups.filter(name=role).exists():
                    raise CommandError(f"Existing account '{username}' is not assigned to the expected role. No data was changed.")
        users = {}
        password = os.environ.get("NSOS_DEMO_PASSWORD")
        if not existing and not password:
            raise CommandError("Set NSOS_DEMO_PASSWORD to a unique, environment-supplied password before creating demo users.")
        if not existing:
            try:
                validate_password(password, user=User(username="manager"))
            except ValidationError as exc:
                raise CommandError("NSOS_DEMO_PASSWORD does not meet Django's password rules.") from exc
        for name, role in DEMO_USERS.items():
            if existing:
                user = User.objects.get(username=name)
            else:
                user = User.objects.create_user(username=name, password=password, first_name=role)
                user.groups.add(Group.objects.get(name=role))
            users[name] = user
        categories = {name: Category.objects.create(name=name) for name in ("Books & paper", "Writing materials", "Office supplies", "School supplies")}
        data = [
            ("NB001", "Exercise book · 96 pages", "Books & paper", "2000.00", 80, 20),
            ("NB002", "Counter book · 2 quire", "Books & paper", "6500.00", 30, 10),
            ("PP001", "A4 photocopy paper · ream", "Books & paper", "22000.00", 12, 10),
            ("PN001", "Blue ballpoint pen", "Writing materials", "1000.00", 100, 25),
            ("PN002", "Black ballpoint pen", "Writing materials", "1000.00", 70, 20),
            ("PC001", "HB pencil", "Writing materials", "500.00", 50, 15),
            ("MK001", "Whiteboard marker", "Writing materials", "3500.00", 6, 6),
            ("FL001", "Box file", "Office supplies", "8000.00", 18, 5),
            ("ST001", "Office stapler", "Office supplies", "12000.00", 4, 5),
            ("EV001", "A4 envelope", "Office supplies", "500.00", 50, 10),
            ("RL001", "30 cm ruler", "School supplies", "1500.00", 35, 10),
            ("MS001", "Mathematical set", "School supplies", "8500.00", 20, 5),
        ]
        products = {}
        for code, name, category, price, opening, reorder in data:
            products[code] = Product.objects.create(code=code, name=name, category=categories[category],
                selling_price=Decimal(price), opening_stock=opening, reorder_level=reorder)
        supplier = Supplier.objects.create(name="Nansana Stationery Wholesalers", phone="", address="Nansana trading centre")
        other = Supplier.objects.create(name="Kampala Paper Depot", phone="", address="Kampala")

        def stamp(days, hour):
            return timezone.make_aware(datetime.combine(base_date + timedelta(days=days), time(hour)), timezone.get_current_timezone())

        received = record_purchase(user=users["manager"], supplier=supplier, lines=[
            {"product": products["NB001"], "quantity": 40, "unit_cost": Decimal("1400.00")},
            {"product": products["PN001"], "quantity": 50, "unit_cost": Decimal("650.00")},
        ])
        receive_purchase(user=users["manager"], purchase_id=received.pk)
        Purchase.objects.filter(pk=received.pk).update(date=stamp(-2, 9), received_at=stamp(-1, 10))
        pending = record_purchase(user=users["manager"], supplier=other, lines=[
            {"product": products["PP001"], "quantity": 20, "unit_cost": Decimal("17500.00")},
            {"product": products["ST001"], "quantity": 10, "unit_cost": Decimal("8500.00")},
        ])
        Purchase.objects.filter(pk=pending.pk).update(date=stamp(0, 8))
        demo_sales = [(-1, 11, "cashier", [("NB001", 4), ("PN001", 5)]),
                      (-1, 14, "manager", [("MS001", 2), ("RL001", 2)]),
                      (0, 9, "cashier", [("PP001", 2), ("NB002", 1)]),
                      (0, 10, "cashier", [("NB001", 6), ("PN001", 10), ("PC001", 4)]),
                      (0, 11, "manager", [("FL001", 2), ("EV001", 10)])]
        for days, hour, username, lines in demo_sales:
            sale = complete_sale(user=users[username], lines=[{"product": products[code], "quantity": qty} for code, qty in lines])
            Sale.objects.filter(pk=sale.pk).update(date=stamp(days, hour))
        self.stdout.write(self.style.SUCCESS(f"Demo ready for {base_date}: 12 products, 2 suppliers, 2 purchases, 5 sales."))
        self.stdout.write("Demo accounts and sample records are ready. Credentials are supplied through the local environment.")
