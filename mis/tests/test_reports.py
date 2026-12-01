from datetime import datetime
from decimal import Decimal
from django.utils import timezone
from mis.models import Product, Purchase, Sale
from mis.services import complete_sale, receive_purchase, record_purchase
from .base import MisTestCase


class ReportTests(MisTestCase):
    def setUp(self):
        self.client.force_login(self.manager)
        self.old_sale = complete_sale(user=self.cashier, lines=[{'product': self.product, 'quantity': 1}])
        self.in_sale = complete_sale(user=self.manager, lines=[{'product': self.product, 'quantity': 2}, {'product': self.second, 'quantity': 1}])
        self.new_sale = complete_sale(user=self.cashier, lines=[{'product': self.second, 'quantity': 1}])
        for sale, day, hour in [(self.old_sale, 1, 23), (self.in_sale, 2, 0), (self.new_sale, 3, 0)]:
            Sale.objects.filter(pk=sale.pk).update(date=timezone.make_aware(datetime(2026, 11, day, hour)))
        self.purchase = record_purchase(user=self.manager, supplier=self.supplier,
            lines=[{'product': self.product, 'quantity': 2, 'unit_cost': Decimal('500')}])
        receive_purchase(user=self.manager, purchase_id=self.purchase.pk)
        self.pending = record_purchase(user=self.manager, supplier=self.supplier,
            lines=[{'product': self.second, 'quantity': 3, 'unit_cost': Decimal('1000')}])
        Purchase.objects.all().update(date=timezone.make_aware(datetime(2026, 11, 2, 15)))

    def test_inclusive_date_filtered_sales_best_sellers_and_purchases(self):
        response = self.client.get('/reports/?start=2026-11-02&end=2026-11-02')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['sales_total'], Decimal('4500'))
        self.assertEqual(response.context['sales_count'], 1)
        self.assertEqual(list(response.context['sales_page']), [self.in_sale])
        best = list(response.context['best_sellers'])
        self.assertEqual(best[0]['product__code'], 'PEN')
        self.assertEqual(best[0]['units'], 2)
        self.assertEqual(best[0]['revenue'], Decimal('2000'))
        self.assertEqual(response.context['purchase_total'], Decimal('4000'))
        self.assertEqual(response.context['received_total'], Decimal('1000'))
        self.assertEqual(response.context['purchases_page'].paginator.count, 2)

    def test_reports_all_history_and_open_ended_date(self):
        response = self.client.get('/reports/')
        self.assertEqual(response.context['sales_total'], Decimal('8000'))
        response = self.client.get('/reports/?start=2026-11-03')
        self.assertEqual(response.context['sales_total'], Decimal('2500'))
        self.assertEqual(response.context['purchase_total'], Decimal('0'))
        response = self.client.get('/reports/?end=2026-11-01')
        self.assertEqual(response.context['sales_total'], Decimal('1000'))

    def test_invalid_range_and_invalid_date_show_errors_not_unfiltered_results(self):
        for query in ('start=2026-11-04&end=2026-11-01', 'start=invalid'):
            response = self.client.get('/reports/?' + query)
            self.assertFalse(response.context['valid'])
            self.assertEqual(response.context['sales_count'], 0)
            self.assertEqual(response.context['sales_total'], Decimal('0'))

    def test_empty_report_period(self):
        response = self.client.get('/reports/?start=2020-01-01&end=2020-01-02')
        self.assertEqual(response.context['sales_total'], Decimal('0'))
        self.assertContains(response, 'No sales in this period')

    def test_reports_use_price_snapshots(self):
        Product.objects.update(selling_price=Decimal('99999'))
        response = self.client.get('/reports/')
        self.assertEqual(response.context['sales_total'], Decimal('8000'))
        self.assertEqual(sum(row['revenue'] for row in response.context['best_sellers']), Decimal('8000'))

    def test_dashboard_today_totals_low_stock_and_inventory(self):
        sale = complete_sale(user=self.cashier, lines=[{'product': self.product, 'quantity': 1}])
        Product.objects.filter(pk=self.product.pk).update(current_stock=5)
        response = self.client.get('/dashboard/')
        self.assertEqual(response.context['daily_total'], sale.total_amount)
        self.assertEqual(response.context['daily_count'], 1)
        self.assertEqual(response.context['low_count'], 1)
        self.assertEqual(response.context['product_count'], 2)
        self.assertEqual(response.context['pending_count'], 1)
        self.assertEqual(response.context['inventory']['units'], 23)
        self.assertEqual(response.context['inventory']['value'], Decimal('50000'))
