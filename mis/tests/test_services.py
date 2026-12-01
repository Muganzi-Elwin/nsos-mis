from decimal import Decimal
from unittest.mock import patch
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import OperationalError
from mis.models import Product, Purchase, Sale, SaleItem
from mis.services import MAX_QUANTITY, complete_sale, receive_purchase, record_purchase
from .base import MisTestCase


class ServiceTests(MisTestCase):
    def purchase(self, quantity=5):
        return record_purchase(user=self.manager, supplier=self.supplier,
            lines=[{'product': self.product, 'quantity': quantity, 'unit_cost': Decimal('700.25')},
                   {'product': self.second, 'quantity': 2, 'unit_cost': Decimal('1700')}])

    def test_multi_product_sale_deducts_and_totals(self):
        sale = complete_sale(user=self.cashier, lines=[{'product': self.product, 'quantity': 2}, {'product': self.second, 'quantity': 3}])
        self.assertEqual(sale.total_amount, Decimal('9500.00'))
        self.assertEqual(sale.items.count(), 2)
        self.assertEqual(sum(item.line_total for item in sale.items.all()), sale.total_amount)
        self.product.refresh_from_db(); self.second.refresh_from_db()
        self.assertEqual((self.product.current_stock, self.second.current_stock), (8, 17))

    def test_insufficient_second_line_rolls_back_first_line_and_sale(self):
        with self.assertRaisesMessage(ValidationError, 'Insufficient stock'):
            complete_sale(user=self.cashier, lines=[{'product': self.product, 'quantity': 2}, {'product': self.second, 'quantity': 21}])
        self.product.refresh_from_db(); self.second.refresh_from_db()
        self.assertEqual((self.product.current_stock, self.second.current_stock), (10, 20))
        self.assertFalse(Sale.objects.exists())
        self.assertFalse(SaleItem.objects.exists())

    def test_sale_exactly_all_stock_then_reject_stale_product(self):
        complete_sale(user=self.cashier, lines=[{'product': self.product, 'quantity': 10}])
        with self.assertRaises(ValidationError):
            complete_sale(user=self.cashier, lines=[{'product': self.product, 'quantity': 1}])
        self.product.refresh_from_db()
        self.assertEqual(self.product.current_stock, 0)

    def test_prices_are_snapshots_and_forged_prices_ignored(self):
        sale = complete_sale(user=self.cashier, lines=[{'product': self.product, 'quantity': 2, 'unit_price': Decimal('0')}])
        self.product.refresh_from_db()
        self.product.selling_price = Decimal('1500')
        self.product.save()
        item = sale.items.get()
        self.assertEqual(item.unit_price, Decimal('1000'))
        self.assertEqual(item.line_total, Decimal('2000'))
        self.assertEqual(sale.total_amount, Decimal('2000'))

    def test_fractional_decimal_price_is_exact(self):
        self.product.selling_price = Decimal('0.10')
        self.product.save()
        sale = complete_sale(user=self.cashier, lines=[{'product': self.product, 'quantity': 3}])
        self.assertEqual(sale.total_amount, Decimal('0.30'))
        self.assertEqual(sale.items.get().line_total, Decimal('0.30'))

    def test_zero_price_is_valid(self):
        self.product.selling_price = Decimal('0')
        self.product.save()
        sale = complete_sale(user=self.cashier, lines=[{'product': self.product, 'quantity': 1}])
        self.assertEqual(sale.total_amount, Decimal('0'))

    def test_recording_purchase_does_not_increase_stock(self):
        purchase = self.purchase()
        self.product.refresh_from_db()
        self.assertEqual(self.product.current_stock, 10)
        self.assertEqual(purchase.status, 'recorded')
        self.assertIsNone(purchase.received_at)
        self.assertEqual(purchase.total_amount, Decimal('6901.25'))

    def test_purchase_received_only_once(self):
        purchase = self.purchase()
        received = receive_purchase(user=self.manager, purchase_id=purchase.pk)
        self.assertEqual(received.status, 'received')
        self.assertIsNotNone(received.received_at)
        with self.assertRaisesMessage(ValidationError, 'already been received'):
            receive_purchase(user=self.manager, purchase_id=purchase.pk)
        self.product.refresh_from_db(); self.second.refresh_from_db()
        self.assertEqual((self.product.current_stock, self.second.current_stock), (15, 22))
        self.assertEqual(purchase.items.get(product=self.product).unit_cost, Decimal('700.25'))

    def test_empty_purchase_cannot_be_received(self):
        purchase = Purchase.objects.create(supplier=self.supplier, creator=self.manager)
        with self.assertRaises(ValidationError):
            receive_purchase(user=self.manager, purchase_id=purchase.pk)

    def test_stock_consistency_across_workflows(self):
        received = self.purchase()
        receive_purchase(user=self.manager, purchase_id=received.pk)
        self.purchase(quantity=100)  # Pending stock must not be counted.
        complete_sale(user=self.cashier, lines=[{'product': self.product, 'quantity': 3}])
        complete_sale(user=self.manager, lines=[{'product': self.product, 'quantity': 4}])
        self.product.refresh_from_db()
        bought = sum(self.product.purchase_items.filter(purchase__status='received').values_list('quantity', flat=True))
        sold = sum(self.product.sale_items.values_list('quantity', flat=True))
        self.assertEqual(self.product.current_stock, self.product.opening_stock + bought - sold)
        self.assertEqual(self.product.current_stock, 8)

    def test_invalid_quantities_and_duplicate_or_empty_lines(self):
        for quantity in (0, -1, Decimal('1.5'), True, '1', MAX_QUANTITY + 1):
            with self.subTest(quantity=quantity), self.assertRaises(ValidationError):
                complete_sale(user=self.cashier, lines=[{'product': self.product, 'quantity': quantity}])
        for lines in ([], [{'product': self.product, 'quantity': 1}] * 2, [{'product': self.product, 'quantity': 1}] * 101):
            with self.assertRaises(ValidationError):
                complete_sale(user=self.cashier, lines=lines)

    def test_invalid_purchase_costs(self):
        for cost in (Decimal('-1'), Decimal('1.001'), Decimal('NaN'), Decimal('Infinity'), 1.5, None):
            with self.subTest(cost=cost), self.assertRaises(ValidationError):
                record_purchase(user=self.manager, supplier=self.supplier, lines=[{'product': self.product, 'quantity': 1, 'unit_cost': cost}])
        self.assertFalse(Purchase.objects.exists())

    def test_inactive_product_rejected_for_new_transactions(self):
        self.product.is_active = False; self.product.save()
        with self.assertRaises(ValidationError):
            complete_sale(user=self.cashier, lines=[{'product': self.product, 'quantity': 1}])
        with self.assertRaises(ValidationError):
            self.purchase()

    def test_previously_recorded_purchase_can_receive_inactive_stock(self):
        purchase = self.purchase()
        self.product.is_active = False; self.product.save()
        receive_purchase(user=self.manager, purchase_id=purchase.pk)
        self.product.refresh_from_db()
        self.assertEqual(self.product.current_stock, 15)

    def test_receipt_overflow_rolls_back_status_and_every_product(self):
        purchase = self.purchase()
        Product.objects.filter(pk=self.second.pk).update(current_stock=MAX_QUANTITY)
        with self.assertRaises(ValidationError):
            receive_purchase(user=self.manager, purchase_id=purchase.pk)
        self.product.refresh_from_db(); purchase.refresh_from_db()
        self.assertEqual(self.product.current_stock, 10)
        self.assertEqual(purchase.status, 'recorded')
        self.assertIsNone(purchase.received_at)

    def test_sale_total_overflow_rolls_back(self):
        self.product.selling_price = Decimal('999999999999.99'); self.product.save()
        with self.assertRaises(ValidationError):
            complete_sale(user=self.cashier, lines=[{'product': self.product, 'quantity': 2}])
        self.product.refresh_from_db()
        self.assertEqual(self.product.current_stock, 10)

    def test_service_authorization(self):
        for user in (self.storekeeper, self.other_cashier):
            with self.assertRaises(PermissionDenied):
                record_purchase(user=user, supplier=self.supplier, lines=[{'product': self.product, 'quantity': 1, 'unit_cost': Decimal('1')}])
        with self.assertRaises(PermissionDenied):
            complete_sale(user=self.storekeeper, lines=[{'product': self.product, 'quantity': 1}])
        self.cashier.is_active = False
        with self.assertRaises(PermissionDenied):
            complete_sale(user=self.cashier, lines=[{'product': self.product, 'quantity': 1}])

    def test_busy_database_gives_retry_message(self):
        with patch('mis.services.Product.objects.in_bulk', side_effect=OperationalError('database is locked')):
            with self.assertRaisesMessage(ValidationError, 'please try again'):
                complete_sale(user=self.cashier, lines=[{'product': self.product, 'quantity': 1}])
        self.assertFalse(Sale.objects.exists())
