from html.parser import HTMLParser
from pathlib import Path

from django.conf import settings
from django.contrib.staticfiles.handlers import StaticFilesHandler
from django.core.handlers.wsgi import WSGIHandler
from django.test import RequestFactory, SimpleTestCase

from .base import MisTestCase


class NavigationParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_nav = False
        self.links = []
        self.active = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'nav' and attrs.get('id') == 'main-navigation':
            self.in_nav = True
        if tag == 'a' and self.in_nav:
            self.links.append(attrs.get('href'))
            if attrs.get('aria-current') == 'page':
                self.active.append(attrs.get('href'))

    def handle_endtag(self, tag):
        if tag == 'nav':
            self.in_nav = False


class NavigationTests(MisTestCase):
    def navigation(self, user, url):
        self.client.force_login(user)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        parser = NavigationParser()
        parser.feed(response.content.decode())
        return parser

    def test_restricted_navigation_contains_only_authorized_links(self):
        cashier = self.navigation(self.cashier, '/products/')
        self.assertEqual(set(cashier.links), {'/products/', '/products/?low=1', '/sales/new/', '/sales/'})
        storekeeper = self.navigation(self.storekeeper, '/products/')
        self.assertEqual(set(storekeeper.links), {'/products/', '/products/?low=1'})

    def test_inventory_and_low_stock_have_distinct_active_states(self):
        self.assertEqual(self.navigation(self.manager, '/products/').active, ['/products/'])
        self.assertEqual(self.navigation(self.manager, '/products/?low=1').active, ['/products/?low=1'])

    def test_management_edit_pages_highlight_their_parent(self):
        for path, parent in [(f'/products/{self.product.pk}/edit/', '/products/'),
                             (f'/suppliers/{self.supplier.pk}/edit/', '/suppliers/'),
                             (f'/users/{self.cashier.pk}/edit/', '/users/'),
                             ('/purchases/new/', '/purchases/')]:
            with self.subTest(path=path):
                self.assertEqual(self.navigation(self.manager, path).active, [parent])

    def test_business_branding_and_accessible_invalid_login(self):
        response = self.client.post('/login/', {'username': 'missing', 'password': 'invalid'})
        self.assertContains(response, 'NSOS Management Information System')
        self.assertContains(response, 'Nansana Stationery &amp; Office Supplies')
        self.assertContains(response, 'role="alert"')
        self.assertContains(response, 'csrfmiddlewaretoken')
        for path in Path(settings.BASE_DIR, 'templates').rglob('*.html'):
            content = path.read_text().lower()
            for term in ('bugema university', 'examination prototype', 'classroom'):
                self.assertNotIn(term, content)


class StaticAssetTests(SimpleTestCase):
    def test_development_static_handler_serves_local_assets(self):
        handler = StaticFilesHandler(WSGIHandler())
        for asset, mime in [('app.css', 'text/css'), ('app.js', 'text/javascript'), ('sale.js', 'text/javascript')]:
            request = RequestFactory().get('/static/mis/' + asset)
            response = handler.serve(request)
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response['Content-Type'].startswith(mime))
            self.assertGreater(len(b''.join(response.streaming_content)), 100)
            response.close()


class SalePresentationTests(MisTestCase):
    def test_manager_and_cashier_receipts_use_issued_by(self):
        from mis.services import complete_sale
        for issuer in (self.manager, self.cashier):
            sale = complete_sale(user=issuer, lines=[{'product': self.product, 'quantity': 1}])
            self.client.force_login(issuer)
            response = self.client.get(f'/sales/{sale.pk}/receipt/')
            self.assertContains(response, f'Issued by: {issuer.username}')
            self.assertNotContains(response, 'Cashier:')
            self.assertContains(self.client.get('/sales/'), '<th scope="col">Issued by</th>', html=True)
        self.client.force_login(self.manager)
        self.assertContains(self.client.get('/reports/'), '<th scope="col">Issued by</th>', html=True)
        self.assertContains(self.client.get('/dashboard/'), 'Receipt / issued by')

    def test_sale_total_and_confirmation_have_separate_sections(self):
        self.client.force_login(self.cashier)
        response = self.client.get('/sales/new/')
        self.assertContains(response, 'aria-labelledby="total-heading"')
        self.assertContains(response, '<h2 id="total-heading">Sale total (UGX)</h2>', html=True)
        self.assertContains(response, 'aria-labelledby="review-heading" hidden')
        self.assertContains(response, 'id="complete-sale"')
