from io import StringIO
from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from unittest.mock import patch
from mis.models import Category, Product, Purchase, Sale, Supplier
from .base import MisTestCase


class SeedTests(TestCase):
    def test_deterministic_seed_and_repeat_does_not_duplicate_or_reset_passwords(self):
        with patch.dict('os.environ', {'NSOS_DEMO_PASSWORD': 'Test-Only-Seed-Password!'}):
            call_command('seed_demo', date='2026-11-29', stdout=StringIO())
        self.assertEqual(Product.objects.count(), 12)
        self.assertEqual(Supplier.objects.count(), 2)
        self.assertFalse(Supplier.objects.filter(name__icontains='demo').exists())
        self.assertFalse(Supplier.objects.filter(address__icontains='fictional').exists())
        self.assertEqual(Purchase.objects.count(), 2)
        self.assertEqual(Sale.objects.count(), 5)
        self.assertEqual(Sale.objects.filter(date__date='2026-11-29').count(), 3)
        self.assertTrue(User.objects.get(username='cashier').check_password('Test-Only-Seed-Password!'))
        for product in Product.objects.all():
            bought = sum(product.purchase_items.filter(purchase__status='received').values_list('quantity', flat=True))
            sold = sum(product.sale_items.values_list('quantity', flat=True))
            self.assertEqual(product.current_stock, product.opening_stock + bought - sold)
        user = User.objects.get(username='manager'); user.set_password('Changed-Local-Only!'); user.save()
        with patch.dict('os.environ', {'NSOS_DEMO_PASSWORD': 'Different-Password!'}):
            call_command('seed_demo', date='2026-12-01', stdout=StringIO())
        self.assertEqual(Sale.objects.count(), 5)
        user.refresh_from_db(); self.assertTrue(user.check_password('Changed-Local-Only!'))

    def test_seed_requires_environment_password_on_fresh_database(self):
        with patch.dict('os.environ', {}, clear=True), self.assertRaises(CommandError):
            call_command('seed_demo', stdout=StringIO())
        self.assertFalse(User.objects.exists())
        self.assertFalse(Product.objects.exists())

    def test_hosted_account_setup_is_idempotent_and_never_resets_passwords(self):
        passwords = {
            'NSOS_MANAGER_PASSWORD': 'Qp7!vM2#kZ8rB4',
            'NSOS_CASHIER_PASSWORD': 'Nw4$yL9!cR3tF6',
            'NSOS_STOREKEEPER_PASSWORD': 'Jx8@qP5%vD2mH7',
        }
        with patch.dict('os.environ', passwords):
            call_command('create_demo_users', stdout=StringIO())
        manager = User.objects.get(username='manager')
        manager.set_password('Changed-Test-Password!')
        manager.save(update_fields=['password'])
        users_before = User.objects.count()
        with patch.dict('os.environ', {}, clear=True):
            call_command('create_demo_users', stdout=StringIO())
        manager.refresh_from_db()
        self.assertTrue(manager.check_password('Changed-Test-Password!'))
        self.assertEqual(User.objects.count(), users_before)
        self.assertTrue(User.objects.get(username='cashier').groups.filter(name='Cashier').exists())

    def test_seed_refuses_existing_business_data(self):
        Category.objects.create(name='Existing category')
        with self.assertRaises(CommandError):
            call_command('seed_demo', stdout=StringIO())
        self.assertFalse(User.objects.filter(username='manager').exists())
        self.assertEqual(Category.objects.count(), 1)

    def test_seed_rejects_invalid_date_and_partial_username_collision(self):
        with self.assertRaises(CommandError):
            call_command('seed_demo', date='bad-date', stdout=StringIO())
        User.objects.create_user('manager')
        with self.assertRaises(CommandError):
            call_command('seed_demo', stdout=StringIO())
        self.assertFalse(Product.objects.exists())


class SearchTests(MisTestCase):
    def test_search_1000_products_is_paginated_and_has_bounded_queries(self):
        Product.objects.bulk_create([Product(category=self.category, code=f'LOAD-{i:04d}', name=f'Search stationery {i:04d}',
            selling_price='1000.00', opening_stock=10, current_stock=10) for i in range(1000)])
        self.client.force_login(self.manager)
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get('/products/?q=Search')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['page_obj'].paginator.count, 1000)
        self.assertEqual(len(response.context['page_obj']), 25)
        self.assertLessEqual(len(queries), 15)
        response = self.client.get('/products/?q=LOAD-0999')
        self.assertEqual(response.context['page_obj'].paginator.count, 1)
        self.assertContains(response, 'Search stationery 0999')
        self.assertContains(self.client.get('/products/?q=Search'), 'q=Search&amp;page=2')
