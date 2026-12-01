"""Render local review snapshots without persisting sessions or changing records.

Run with .venv/bin/python scripts/prepare_ui_review.py, then open .ui-review/
HTML files in Firefox. The cart check snapshot exercises browser DOM events and
cancels final submission; it never completes a sale.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django

django.setup()
from django.contrib.auth.models import User
from django.db import transaction
from django.test import Client, override_settings

output = ROOT / '.ui-review'
output.mkdir(exist_ok=True)
with transaction.atomic(), override_settings(ALLOWED_HOSTS=['testserver']):
    client = Client()
    pages = {'login': client.get('/login/').content.decode()}
    manager = User.objects.filter(is_active=True, groups__name='Manager').first()
    if not manager:
        raise SystemExit('A local manager account is needed for review snapshots.')
    client.force_login(manager)
    for name, url in {'dashboard': '/dashboard/', 'sale': '/sales/new/', 'history': '/sales/'}.items():
        response = client.get(url)
        assert response.status_code == 200
        pages[name] = response.content.decode()
    for name, html in pages.items():
        html = html.replace('/static/mis/', (ROOT / 'static/mis').as_uri() + '/')
        layout_script = '<script src="' + (ROOT / 'scripts/ui_layout_checks.js').as_uri() + '"></script>'
        (output / f'{name}.html').write_text(html.replace('</body>', layout_script + '</body>'))
        if name == 'sale':
            script = '<script src="' + (ROOT / 'scripts/cart_browser_checks.js').as_uri() + '"></script>'
            (output / 'sale-check.html').write_text(html.replace('</body>', script + layout_script + '</body>'))
    transaction.set_rollback(True)
print('Review snapshots saved in .ui-review; temporary database writes rolled back.')
