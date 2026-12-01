"""Requested acceptance scenario, exercised through HTTP against Django's test DB."""
from decimal import Decimal
from django.test import Client
from django.utils import timezone
from mis.models import Product, Purchase, Sale
from .base import MisTestCase


class TransactionAcceptanceTests(MisTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.product.selling_price = Decimal('2500.00')
        cls.product.reorder_level = 4
        cls.product.save()
        cls.second.selling_price = Decimal('1000.00')
        cls.second.save()

    def assert_ledger(self):
        for product in Product.objects.all():
            received = sum(product.purchase_items.filter(purchase__status='received').values_list('quantity', flat=True))
            sold = sum(product.sale_items.values_list('quantity', flat=True))
            self.assertEqual(product.current_stock, product.opening_stock + received - sold)
            self.assertGreaterEqual(product.current_stock, 0)
        for sale in Sale.objects.prefetch_related('items'):
            self.assertEqual(sale.total_amount, sum((i.quantity * i.unit_price for i in sale.items.all()), Decimal('0')))

    def record_purchase(self):
        self.client.force_login(self.manager)
        data = self.sale_data([(self.product.pk, 5)])
        data.update(supplier=self.supplier.pk, **{'items-0-unit_cost': '2000.00'})
        response = self.client.post('/purchases/new/', data)
        self.assertEqual(response.status_code, 302)
        return Purchase.objects.get()

    def test_full_purchase_sale_receipt_and_report_acceptance(self):
        purchase = self.record_purchase()
        self.product.refresh_from_db()
        self.assertEqual(self.product.current_stock, 10)
        self.assertEqual(purchase.total_amount, Decimal('10000'))
        self.assertContains(self.client.get(f'/purchases/{purchase.pk}/'), '10,000.00')
        receipt_url = f'/purchases/{purchase.pk}/receive/'
        self.client.post(receipt_url)
        self.product.refresh_from_db(); purchase.refresh_from_db()
        self.assertEqual(self.product.current_stock, 15)
        self.assertEqual(purchase.status, 'received')
        received_at = purchase.received_at
        self.assertContains(self.client.post(receipt_url, follow=True), 'already been received')
        self.product.refresh_from_db(); purchase.refresh_from_db()
        self.assertEqual(self.product.current_stock, 15)
        self.assertEqual(purchase.received_at, received_at)

        self.client.logout()
        self.assertTrue(self.client.login(username=self.cashier.username, password='Test-Only-Password!'))
        response = self.client.get('/products/', {'q': self.product.code})
        self.assertEqual(response.context['page_obj'].paginator.count, 1)
        catalog = self.client.get('/sales/new/').context['catalog']
        chosen = next(p for p in catalog if p['id'] == str(self.product.pk))
        self.assertEqual((chosen['price'], chosen['stock']), ('2500.00', 15))
        response = self.client.post('/sales/new/', self.sale_data([(self.product.pk, 3)]))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Sale.objects.count(), 1)
        sale = Sale.objects.get()
        self.assertEqual(sale.total_amount, Decimal('7500.00'))
        self.product.refresh_from_db()
        self.assertEqual(self.product.current_stock, 12)
        item = sale.items.get()
        self.assertEqual((item.product_id, item.quantity, item.unit_price, item.line_total),
                         (self.product.pk, 3, Decimal('2500'), Decimal('7500')))
        receipt = self.client.get(response.url)
        for value in (f'NSOS-{sale.pk:05d}', timezone.localtime(sale.date).strftime('%d %b %Y, %H:%M'),
                      f'Issued by: {self.cashier.username}', self.product.name, self.product.code,
                      '2,500.00', '7,500.00'):
            self.assertContains(receipt, value)
        self.client.get(response.url)  # Receipt refresh must not save another sale.
        self.assertEqual(Sale.objects.count(), 1)
        self.assertContains(self.client.post('/sales/new/', self.sale_data([(self.product.pk, 13)])), 'Insufficient stock')
        self.product.refresh_from_db()
        self.assertEqual(self.product.current_stock, 12)
        self.assertEqual(Sale.objects.count(), 1)

        self.product.selling_price = Decimal('4000'); self.product.save()
        receipt = self.client.get(f'/sales/{sale.pk}/receipt/')
        self.assertContains(receipt, '2,500.00')
        self.assertContains(receipt, '7,500.00')
        self.assertNotContains(receipt, '4,000.00')
        self.assertEqual(self.client.post('/sales/new/', self.sale_data([(self.product.pk, 2), (self.second.pk, 2)])).status_code, 302)
        self.assertEqual(Sale.objects.count(), 2)
        self.assertEqual(Sale.objects.latest('pk').total_amount, Decimal('10000'))
        self.client.force_login(self.manager)
        today = timezone.localdate().isoformat()
        report = self.client.get('/reports/', {'start': today, 'end': today})
        self.assertEqual(report.context['sales_total'], Decimal('17500'))
        self.assertEqual(report.context['purchase_total'], Decimal('10000'))
        self.assertEqual(report.context['received_total'], Decimal('10000'))
        self.assertEqual(report.context['sales_count'], 2)
        self.assertEqual(self.client.get('/sales/').context['page_obj'].paginator.count, 2)
        dashboard = self.client.get('/dashboard/')
        self.assertEqual(dashboard.context['daily_total'], Decimal('17500'))
        self.assertEqual(dashboard.context['daily_count'], 2)
        self.assertEqual(dashboard.context['inventory']['units'], 28)
        self.assertEqual(dashboard.context['inventory']['value'], Decimal('58000'))
        self.assertEqual(dashboard.context['pending_count'], 0)
        empty = self.client.get('/reports/?start=2000-01-01&end=2000-01-02')
        self.assertEqual(empty.context['sales_total'], Decimal('0'))
        self.assertEqual(empty.context['purchase_total'], Decimal('0'))
        inventory = self.client.get('/products/', {'q': self.product.code})
        self.assertEqual(list(inventory.context['page_obj'])[0].current_stock, 10)
        self.assert_ledger()

    def test_stock_changes_require_role_and_csrf(self):
        purchase = self.record_purchase()
        client = Client(enforce_csrf_checks=True)
        for user in (self.manager, self.cashier, self.storekeeper):
            client.force_login(user)
            self.assertEqual(client.post('/sales/new/', self.sale_data([(self.product.pk, 1)])).status_code, 403)
            self.assertEqual(client.post(f'/purchases/{purchase.pk}/receive/').status_code, 403)
        for user in (self.cashier, self.storekeeper):
            self.client.force_login(user)
            for url in ('/purchases/new/', f'/purchases/{purchase.pk}/receive/', f'/products/{self.product.pk}/edit/'):
                self.assertEqual(self.client.post(url, {}).status_code, 403)
        self.client.force_login(self.storekeeper)
        self.assertEqual(self.client.post('/sales/new/', self.sale_data()).status_code, 403)
        self.product.refresh_from_db()
        self.assertEqual(self.product.current_stock, 10)
        self.assertFalse(Sale.objects.exists())
        self.assert_ledger()

    def test_failed_later_line_leaves_no_partial_transaction(self):
        self.client.force_login(self.cashier)
        response = self.client.post('/sales/new/', self.sale_data([(self.second.pk, 2), (self.product.pk, 11)]))
        self.assertContains(response, 'Insufficient stock')
        self.assertFalse(Sale.objects.exists())
        self.second.refresh_from_db(); self.product.refresh_from_db()
        self.assertEqual((self.second.current_stock, self.product.current_stock), (20, 10))
        self.assert_ledger()
