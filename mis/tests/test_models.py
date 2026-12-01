from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from mis.models import Product, Purchase, PurchaseItem, Sale, SaleItem
from mis.services import complete_sale, record_purchase, receive_purchase
from .base import MisTestCase


class ModelTests(MisTestCase):
    def assert_constraint(self, operation):
        with self.assertRaises(IntegrityError), transaction.atomic():
            operation()

    def test_opening_stock_initializes_current_stock(self):
        self.assertEqual(self.product.current_stock, 10)

    def test_stock_cannot_be_changed_by_normal_model_save(self):
        self.product.current_stock = 50
        with self.assertRaises(ValidationError):
            self.product.save()

    def test_opening_stock_fixed_after_creation(self):
        self.product.opening_stock = 50
        with self.assertRaises(ValidationError):
            self.product.save()

    def test_negative_stock_database_constraint(self):
        self.assert_constraint(lambda: Product.objects.filter(pk=self.product.pk).update(current_stock=-1))

    def test_negative_price_database_constraint(self):
        self.assert_constraint(lambda: Product.objects.filter(pk=self.product.pk).update(selling_price=-1))

    def test_negative_opening_and_reorder_database_constraints(self):
        for field in ('opening_stock', 'reorder_level'):
            self.assert_constraint(lambda: Product.objects.filter(pk=self.product.pk).update(**{field: -1}))

    def test_unique_product_code(self):
        self.assert_constraint(lambda: Product.objects.create(category=self.category, code='PEN', name='Duplicate', selling_price=1))

    def test_purchase_positive_quantity_nonnegative_cost_unique_line(self):
        purchase = Purchase.objects.create(supplier=self.supplier, creator=self.manager)
        for quantity, cost in [(0, 1), (-1, 1), (1, -1)]:
            self.assert_constraint(lambda: PurchaseItem.objects.create(purchase=purchase, product=self.product, quantity=quantity, unit_cost=cost))
        PurchaseItem.objects.create(purchase=purchase, product=self.product, quantity=1, unit_cost=1)
        self.assert_constraint(lambda: PurchaseItem.objects.create(purchase=purchase, product=self.product, quantity=2, unit_cost=1))

    def test_purchase_status_must_match_received_time(self):
        purchase = Purchase.objects.create(supplier=self.supplier, creator=self.manager)
        self.assert_constraint(lambda: Purchase.objects.filter(pk=purchase.pk).update(status='received'))
        self.assert_constraint(lambda: Purchase.objects.filter(pk=purchase.pk).update(status='invalid'))

    def test_sale_constraints(self):
        sale = Sale.objects.create(user=self.cashier, total_amount=0)
        self.assert_constraint(lambda: Sale.objects.filter(pk=sale.pk).update(total_amount=-1))
        for quantity, price in [(0, Decimal('1')), (-1, Decimal('1')), (1, Decimal('-1'))]:
            self.assert_constraint(lambda: SaleItem.objects.create(sale=sale, product=self.product, quantity=quantity, unit_price=price))
        item = SaleItem.objects.create(sale=sale, product=self.product, quantity=2, unit_price=Decimal('2.50'))
        self.assertEqual(item.line_total, Decimal('5.00'))
        self.assert_constraint(lambda: SaleItem.objects.filter(pk=item.pk).update(line_total=4))
        self.assert_constraint(lambda: SaleItem.objects.create(sale=sale, product=self.product, quantity=1, unit_price=Decimal('1')))

    def test_sale_and_items_are_immutable(self):
        sale = complete_sale(user=self.cashier, lines=[{'product': self.product, 'quantity': 1}])
        for record in (sale, sale.items.get()):
            with self.assertRaises(ValidationError):
                record.save()
            with self.assertRaises(ValidationError):
                record.delete()

    def test_received_purchase_and_items_are_immutable_including_stale_instances(self):
        purchase = record_purchase(user=self.manager, supplier=self.supplier,
            lines=[{'product': self.product, 'quantity': 1, 'unit_cost': Decimal('500')}])
        item = purchase.items.get()
        receive_purchase(user=self.manager, purchase_id=purchase.pk)
        for record in (purchase, item):
            with self.assertRaises(ValidationError):
                record.save()
            with self.assertRaises(ValidationError):
                record.delete()
        with self.assertRaises(ValidationError):
            PurchaseItem.objects.create(purchase=purchase, product=self.second, quantity=1, unit_cost=1)

    def test_product_and_user_history_protected(self):
        complete_sale(user=self.cashier, lines=[{'product': self.product, 'quantity': 1}])
        with self.assertRaises(ValidationError):
            self.product.delete()
        with self.assertRaises(ProtectedError):
            Product.objects.filter(pk=self.product.pk).delete()
        with self.assertRaises(ProtectedError):
            self.cashier.delete()
        with self.assertRaises(ProtectedError):
            self.category.delete()

    def test_supplier_history_protected(self):
        Purchase.objects.create(supplier=self.supplier, creator=self.manager)
        with self.assertRaises(ProtectedError):
            self.supplier.delete()
