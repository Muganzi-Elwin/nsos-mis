"""Live Firefox transaction QA with an isolated DB, server and browser profile.

Run: .venv/bin/python scripts/run_transaction_browser_qa.py
Requires local Firefox and permission to bind loopback ports. No packages needed.
Keeps evidence under ignored .qa-runs/. Never uses the application database.
"""
import hashlib
import json
import os
from pathlib import Path
import socket
import secrets
import subprocess
import sys
import tempfile
import threading
from decimal import Decimal
from wsgiref.simple_server import make_server, WSGIRequestHandler

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from firefox_driver import Firefox


def digest():
    path = ROOT / 'db.sqlite3'
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


original = digest()
artifacts = ROOT / '.qa-runs'
artifacts.mkdir(exist_ok=True)
run = Path(tempfile.mkdtemp(prefix='transactions-', dir=artifacts))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
from django.conf import settings
# Override only this QA process, before Django opens any connection.
settings.DATABASES['default']['NAME'] = str(run / 'qa.sqlite3')
assert Path(settings.DATABASES['default']['NAME']).resolve() != ROOT / 'db.sqlite3'
import django
django.setup()
from django.core.management import call_command
from django.contrib.auth.models import User, Group
from django.contrib.staticfiles.handlers import StaticFilesHandler
from django.core.handlers.wsgi import WSGIHandler
from django.db import connections
from django.test import Client
from django.utils import timezone
from mis.models import Category, Product, Supplier, Purchase, Sale

call_command('migrate', verbosity=0)
password = secrets.token_urlsafe(24)
for name, role in [('qa_manager', 'Manager'), ('qa_cashier', 'Cashier'), ('qa_storekeeper', 'Storekeeper')]:
    user = User.objects.create_user(name, password=password)
    user.groups.add(Group.objects.get(name=role))
category = Category.objects.create(name='QA stationery')
product = Product.objects.create(category=category, code='QA2500', name='QA Exercise book',
    selling_price=Decimal('2500.00'), opening_stock=10, reorder_level=4)
second = Product.objects.create(category=category, code='QA1000', name='QA Pen',
    selling_price=Decimal('1000.00'), opening_stock=20, reorder_level=4)
supplier = Supplier.objects.create(name='QA Supplier', address='Nansana')
results = []
server = browser = process = None


def record(name, actual):
    results.append({'scenario': name, 'actual': actual, 'status': 'PASS'})
    print(f'PASS: {name}: {actual}', flush=True)


def stock(expected):
    product.refresh_from_db()
    assert product.current_stock == expected, (product.current_stock, expected)


class QuietHandler(WSGIRequestHandler):
    def log_message(self, *args):
        pass


try:
    server = make_server('127.0.0.1', 0, StaticFilesHandler(WSGIHandler()), handler_class=QuietHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f'http://127.0.0.1:{server.server_port}'
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    profile = run / 'firefox'
    profile.mkdir()
    prefs = {'marionette.port': port, 'browser.shell.checkDefaultBrowser': False,
             'browser.startup.homepage_override.mstone': 'ignore',
             'datareporting.healthreport.uploadEnabled': False, 'toolkit.telemetry.enabled': False}
    (profile / 'user.js').write_text('\n'.join(f'user_pref({json.dumps(k)}, {json.dumps(v)});' for k, v in prefs.items()))
    with (run / 'firefox.log').open('w') as log:
        process = subprocess.Popen(['firefox', '--headless', '--no-remote', '--marionette', '--profile', str(profile)], stdout=log, stderr=log)
    browser = Firefox(port, process)
    browser.command('WebDriver:SetWindowRect', {'width': 1366, 'height': 1000})

    def login(name):
        browser.navigate(base + '/login/')
        browser.fill('#id_username', name)
        browser.fill('#id_password', password)
        browser.click('.login-card button[type=submit]')
        browser.wait("!location.pathname.startsWith('/login/')")
        assert name in browser.text()

    def logout():
        browser.click('form[action="/logout/"] button')
        browser.wait("location.pathname === '/login/'")

    def add(p, quantity):
        browser.fill('#product-search', p.code)
        browser.fill('#product-choice', p.pk)
        browser.fill('#add-quantity', quantity)
        browser.click('#add-product')

    login('qa_manager')
    browser.navigate(base + '/purchases/new/')
    browser.fill('#id_supplier', supplier.pk)
    browser.fill('#id_items-0-product', product.pk)
    browser.fill('#id_items-0-quantity', 5)
    browser.fill('#id_items-0-unit_cost', '2000.00')
    browser.click('.transaction-form button[type=submit]')
    browser.wait("/\\/purchases\\/\\d+\\/$/.test(location.pathname)")
    purchase = Purchase.objects.get()
    stock(10)
    assert purchase.status == 'recorded' and purchase.total_amount == Decimal('10000')
    assert '10,000.00' in browser.text()
    record('Purchase recording', '5 units at UGX 2,000; total 10,000; stock remains 10')
    receive_selector = f'form[action="/purchases/{purchase.pk}/receive/"]'
    # Retain the valid browser-rendered form to replay exactly the receipt request.
    browser.execute('sessionStorage.setItem("qaReceipt", document.querySelector(arguments[0]).outerHTML);', receive_selector)
    browser.click(receive_selector + ' button')
    browser.wait("document.body.innerText.includes('Full receipt confirmed')")
    stock(15)
    purchase.refresh_from_db()
    assert purchase.status == 'received' and purchase.received_at
    received_at = purchase.received_at
    browser.screenshot(run / 'purchase-received.png')
    browser.execute('document.body.insertAdjacentHTML("beforeend", sessionStorage.getItem("qaReceipt"));')
    browser.click(receive_selector + ' button')
    browser.wait("document.body.innerText.includes('already been received')")
    stock(15); purchase.refresh_from_db()
    assert purchase.received_at == received_at
    record('Purchase receipt/replay', 'stock 15 after both attempts; receipt timestamp unchanged')
    logout()
    login('qa_cashier')
    browser.navigate(base + '/sales/new/')
    browser.wait("document.querySelector('#sale-cart') && !document.querySelector('#sale-cart').hidden")
    add(product, 2)
    assert 'Unit price: UGX 2,500.00' in browser.text()
    assert 'Available stock: 15' in browser.text()
    browser.fill('#cart-rows input', 3)
    add(second, 1)
    browser.click('#cart-rows tr:nth-child(2) button')
    assert browser.execute("return document.querySelector('#cart-total').textContent;") == '7,500.00'
    browser.click('#review-sale')
    assert '1 product · Total UGX 7,500.00' in browser.text()
    browser.screenshot(run / 'sale-review.png')
    browser.click('#complete-sale')
    browser.wait("/\\/sales\\/\\d+\\/receipt\\/$/.test(location.pathname)")
    stock(12)
    assert Sale.objects.count() == 1
    sale = Sale.objects.get()
    assert sale.total_amount == Decimal('7500')
    item = sale.items.get()
    assert (item.product_id, item.quantity, item.unit_price, item.line_total) == (product.pk, 3, Decimal('2500'), Decimal('7500'))
    receipt_url = base + f'/sales/{sale.pk}/receipt/'
    receipt = browser.text()
    for value in (f'NSOS-{sale.pk:05d}', timezone.localtime(sale.date).strftime('%d %b %Y, %H:%M'),
                  'Issued by: qa_cashier', 'QA Exercise book', 'QA2500', '2,500.00', '7,500.00'):
        assert value in receipt, value
    browser.screenshot(run / 'sale-receipt.png')
    browser.navigate(receipt_url)
    assert Sale.objects.count() == 1
    stock(12)
    record('Cashier UI sale', 'searched, edited to 3, removed second product, reviewed and submitted: UGX 7,500; stock 12; one saved sale')
    record('Receipt fields/refresh', 'number, Kampala timestamp, issuer, product, quantity and totals verified; refresh saved nothing')

    browser.navigate(base + '/sales/new/')
    add(product, 13)
    assert 'Available stock for QA Exercise book: 12' in browser.text()
    assert browser.execute("return document.querySelector('#item-count').textContent;") == '0 products'
    # Bypass only the client guard to verify server enforcement through real HTTP.
    browser.execute('''const f=document.createElement('form'); f.method='POST'; f.action='/sales/new/';
      const data={csrfmiddlewaretoken:document.querySelector('[name=csrfmiddlewaretoken]').value,
      'items-TOTAL_FORMS':'1','items-INITIAL_FORMS':'0','items-0-product':arguments[0],'items-0-quantity':'13'};
      for(const [k,v] of Object.entries(data)){const e=document.createElement('input');e.name=k;e.value=v;f.append(e);}
      document.body.append(f); f.submit();''', str(product.pk))
    browser.wait("document.body.innerText.includes('Insufficient stock')")
    stock(12); assert Sale.objects.count() == 1
    browser.screenshot(run / 'insufficient-stock.png')
    record('Insufficient stock', '13 requested with 12 available: rejected by browser and server; stock 12, one sale')

    browser.navigate(base + '/sales/new/')
    add(product, 2); add(second, 2)
    assert browser.execute("return document.querySelector('#cart-total').textContent;") == '7,000.00'
    browser.click('#review-sale'); browser.click('#complete-sale')
    browser.wait("/\\/sales\\/\\d+\\/receipt\\/$/.test(location.pathname)")
    assert Sale.objects.count() == 2
    assert Sale.objects.latest('pk').total_amount == Decimal('7000')
    stock(10); second.refresh_from_db(); assert second.current_stock == 18
    record('Multi-product UI sale', '2 books + 2 pens = UGX 7,000; stock 10 / 18; two sales total')

    logout(); login('qa_manager')
    browser.navigate(base + f'/products/{product.pk}/edit/')
    browser.fill('#id_selling_price', '4000.00')
    browser.click('.form-card button[type=submit]')
    browser.wait("location.pathname === '/products/'")
    browser.navigate(receipt_url)
    assert '2,500.00' in browser.text() and '7,500.00' in browser.text()
    assert '4,000.00' not in browser.text()
    browser.screenshot(run / 'receipt-after-price-change.png')
    record('Price snapshot', 'price changed through UI to UGX 4,000; original receipt still 2,500 × 3 = 7,500')
    browser.navigate(base + '/dashboard/')
    assert '14,500.00' in browser.text()
    browser.screenshot(run / 'dashboard.png')
    today = timezone.localdate().isoformat()
    browser.navigate(base + f'/reports/?start={today}&end={today}')
    assert '14,500.00' in browser.text() and '10,000.00' in browser.text()
    browser.screenshot(run / 'reports.png')
    browser.navigate(base + '/reports/?start=2000-01-01&end=2000-01-02')
    assert 'No sales in this period' in browser.text()
    browser.navigate(base + '/sales/')
    assert len(browser.execute("return [...document.querySelectorAll('tbody tr')].map(e=>e.innerText);")) == 2
    # Exact report/dashboard context checks use HTTP test client on this same QA DB.
    from django.test.utils import setup_test_environment
    setup_test_environment()
    client = Client(HTTP_HOST='localhost')
    client.force_login(User.objects.get(username='qa_manager'))
    response = client.get('/dashboard/')
    assert response.context['daily_total'] == Decimal('14500')
    assert response.context['daily_count'] == 2
    assert response.context['inventory']['units'] == 28
    assert response.context['inventory']['value'] == Decimal('58000')
    report = client.get('/reports/', {'start': today, 'end': today})
    assert report.context['sales_total'] == Decimal('14500')
    assert report.context['purchase_total'] == report.context['received_total'] == Decimal('10000')
    record('Dashboard/history/reports', 'two sales total 14,500; received purchase 10,000; 28 units valued at current prices 58,000; empty date range excluded records')

    logout(); login('qa_storekeeper')
    browser.navigate(base + '/products/')
    assert 'QA Exercise book' in browser.text()
    browser.navigate(base + '/sales/new/')
    assert 'Access denied' in browser.text()
    browser.navigate(base + '/purchases/')
    assert 'Access denied' in browser.text()
    record('Storekeeper browser authorization', 'inventory accessible; direct sale and purchasing URLs denied')
    for p in Product.objects.all():
        received = sum(p.purchase_items.filter(purchase__status='received').values_list('quantity', flat=True))
        sold = sum(p.sale_items.values_list('quantity', flat=True))
        assert p.current_stock == p.opening_stock + received - sold >= 0
    for s in Sale.objects.prefetch_related('items'):
        assert s.total_amount == sum((i.line_total for i in s.items.all()), Decimal('0'))
    record('Final ledger consistency', 'all stock equals opening + received − sold; sale headers equal item totals')
except Exception as error:
    results.append({'scenario': 'Browser execution', 'status': 'FAIL', 'actual': str(error)})
    if browser:
        try:
            browser.screenshot(run / 'failure.png')
        except Exception:
            pass
    raise
finally:
    if browser:
        browser.close()
    if process:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill(); process.wait()
    if server:
        server.shutdown(); server.server_close()
    connections.close_all()
    unchanged = original == digest()
    results.append({'scenario': 'Original database preservation', 'status': 'PASS' if unchanged else 'FAIL',
                    'actual': 'SHA-256 unchanged' if unchanged else 'Database file changed during run'})
    (run / 'results.json').write_text(json.dumps(results, indent=2))
    print('Evidence:', run.relative_to(ROOT), flush=True)
    assert unchanged, 'Original application database changed during QA'
