from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier

from django.contrib.auth.models import Group, User
from django.core.exceptions import ValidationError
from django.db import close_old_connections, connection, connections
from django.test import TransactionTestCase

from mis.models import Category, Product, Purchase, Sale
from mis.roles import provision_roles
from mis.services import complete_sale, receive_purchase, record_purchase


class SQLiteConcurrencyTests(TransactionTestCase):
    """Use NSOS_TEST_DATABASE for the additional real file-backed SQLite run."""
    def setUp(self):
        provision_roles()
        self.manager = User.objects.create_user('concurrent_manager')
        self.manager.groups.add(Group.objects.get(name='Manager'))
        self.cashier = User.objects.create_user('concurrent_cashier')
        self.cashier.groups.add(Group.objects.get(name='Cashier'))
        category = Category.objects.create(name='Concurrent products')
        self.product = Product.objects.create(category=category, code='ONE', name='Last stock',
            selling_price=Decimal('1000.00'), opening_stock=10)

    def compete(self, operation, user_id):
        barrier = Barrier(2)

        def worker():
            close_old_connections()
            try:
                user = User.objects.get(pk=user_id)
                barrier.wait(timeout=10)
                try:
                    operation(user)
                    return 'success'
                except ValidationError:
                    return 'rejected'
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(worker) for _ in range(2)]
            return [future.result(timeout=20) for future in futures]

    def test_two_sales_cannot_oversell_last_stock(self):
        self.assertEqual(connection.settings_dict['OPTIONS']['transaction_mode'], 'IMMEDIATE')
        outcomes = self.compete(lambda user: complete_sale(user=user,
            lines=[{'product': self.product.pk, 'quantity': 10}]), self.cashier.pk)
        self.assertCountEqual(outcomes, ['success', 'rejected'])
        self.product.refresh_from_db()
        self.assertEqual(self.product.current_stock, 0)
        self.assertEqual(Sale.objects.count(), 1)
        self.assertEqual(Sale.objects.get().total_amount, Decimal('10000'))

    def test_competing_receipts_increase_stock_once(self):
        purchase = record_purchase(user=self.manager, supplier=self.make_supplier(),
            lines=[{'product': self.product.pk, 'quantity': 5, 'unit_cost': Decimal('700')}])
        outcomes = self.compete(lambda user: receive_purchase(user=user, purchase_id=purchase.pk), self.manager.pk)
        self.assertCountEqual(outcomes, ['success', 'rejected'])
        self.product.refresh_from_db(); purchase.refresh_from_db()
        self.assertEqual(self.product.current_stock, 15)
        self.assertEqual(purchase.status, Purchase.Status.RECEIVED)

    def make_supplier(self):
        from mis.models import Supplier
        return Supplier.objects.create(name='Concurrent supplier')
