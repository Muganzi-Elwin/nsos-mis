from decimal import Decimal
from io import StringIO
from django.core.management import call_command
from django.core.management.base import CommandError
from mis.demo_data import clean_supplier_labels
from mis.models import Product, Purchase, Sale, Supplier
from .base import MisTestCase


class SaleCartTests(MisTestCase):
    def setUp(self):
        self.client.force_login(self.cashier)

    def test_catalog_contains_search_fields_and_excludes_inactive_products(self):
        self.second.is_active = False
        self.second.save()
        response = self.client.get('/sales/new/')
        self.assertTemplateUsed(response, 'mis/sale_form.html')
        self.assertEqual(response.context['catalog'], [{'id': str(self.product.pk), 'code': 'PEN',
            'name': 'Pen', 'price': '1000.00', 'stock': 10}])
        self.assertContains(response, 'Search by name or code')
        self.assertContains(response, 'Sales entry requires JavaScript')
        self.assertNotContains(response, 'Omit')
        self.assertContains(response, 'Confirm this sale')

    def test_invalid_post_retains_cart_and_errors(self):
        response = self.client.post('/sales/new/', self.sale_data([(self.product.pk, 0), (self.second.pk, 3)]))
        self.assertEqual(response.context['initial_items'], [{'id': str(self.product.pk), 'quantity': '0'},
            {'id': str(self.second.pk), 'quantity': '3'}])
        self.assertContains(response, 'Ensure this value is greater than or equal to 1')
        self.assertFalse(Sale.objects.exists())

    def test_compacted_cart_after_quantity_edit_and_removal(self):
        # Browser removes a row entirely, then sends sequential form indexes.
        response = self.client.post('/sales/new/', self.sale_data([(self.second.pk, 4)]))
        self.assertEqual(response.status_code, 302)
        sale = Sale.objects.get()
        self.assertEqual(sale.total_amount, Decimal('10000.00'))
        self.assertEqual(sale.items.count(), 1)
        self.product.refresh_from_db()
        self.assertEqual(self.product.current_stock, 10)

    def test_one_hundred_distinct_cart_items(self):
        products = [Product(category=self.category, code=f'CART{i}', name=f'Cart {i}',
            selling_price=Decimal('0.10'), opening_stock=3, current_stock=3) for i in range(100)]
        Product.objects.bulk_create(products)
        response = self.client.post('/sales/new/', self.sale_data([(p.pk, 3) for p in products]))
        self.assertEqual(response.status_code, 302)
        sale = Sale.objects.get()
        self.assertEqual(sale.items.count(), 100)
        self.assertEqual(sale.total_amount, Decimal('30.00'))

    def test_dashboard_labels_and_no_fabricated_sales(self):
        self.client.force_login(self.manager)
        response = self.client.get('/dashboard/')
        self.assertContains(response, 'Products to Restock')
        self.assertNotContains(response, 'Replenishment needed')
        self.assertEqual(response.context['daily_total'], Decimal('0.00'))
        self.assertEqual(response.context['daily_count'], 0)


class SupplierCleanupTests(MisTestCase):
    def setUp(self):
        self.legacy = Supplier.objects.create(name='Kampala Paper Depot (demo)',
            address='Kampala · fictional demo supplier', phone='')
        self.purchase = Purchase.objects.create(supplier=self.legacy, creator=self.manager)

    def test_cleanup_preserves_ids_contacts_and_purchase_data(self):
        before = list(Purchase.objects.values())
        self.assertEqual(clean_supplier_labels(), 1)
        self.legacy.refresh_from_db()
        self.assertEqual(self.legacy.name, 'Kampala Paper Depot')
        self.assertEqual(self.legacy.address, 'Kampala')
        self.assertEqual(self.legacy.phone, '')
        self.assertEqual(list(Purchase.objects.values()), before)
        self.assertEqual(clean_supplier_labels(), 0)

    def test_custom_addresses_are_preserved(self):
        self.legacy.address = 'User maintained location'
        self.legacy.save()
        clean_supplier_labels()
        self.legacy.refresh_from_db()
        self.assertEqual(self.legacy.address, 'User maintained location')

    def test_name_collision_rolls_back_without_merging(self):
        Supplier.objects.create(name='Kampala Paper Depot')
        with self.assertRaises(CommandError):
            clean_supplier_labels()
        self.legacy.refresh_from_db()
        self.assertEqual(self.legacy.name, 'Kampala Paper Depot (demo)')
        self.purchase.refresh_from_db()
        self.assertEqual(self.purchase.supplier_id, self.legacy.pk)

    def test_command_repeatability(self):
        for _ in range(2):
            call_command('clean_supplier_labels', stdout=StringIO())
        self.assertEqual(Purchase.objects.count(), 1)
        self.assertEqual(Supplier.objects.filter(name='Kampala Paper Depot').count(), 1)

    def test_repeated_seed_cleans_legacy_labels_without_resetting_data(self):
        from django.contrib.auth.models import User
        for name in ('manager', 'cashier', 'storekeeper'):
            User.objects.create_user(name)
        before = list(Purchase.objects.values())
        for _ in range(2):
            call_command('seed_demo', stdout=StringIO())
        self.legacy.refresh_from_db()
        self.assertEqual(self.legacy.name, 'Kampala Paper Depot')
        self.assertEqual(list(Purchase.objects.values()), before)
