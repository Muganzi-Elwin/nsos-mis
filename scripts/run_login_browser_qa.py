"""Login regression checks in real Firefox, with no additional dependencies.

Run: python3 scripts/run_login_browser_qa.py
Requires Django dependencies, Firefox, and loopback socket permission.
Uses only a temporary SQLite database, dummy credentials and browser profile.
Screenshots and results are kept under ignored .qa-runs/.
"""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
from wsgiref.simple_server import make_server, WSGIRequestHandler

from firefox_driver import Firefox

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
artifacts = ROOT / '.qa-runs'
artifacts.mkdir(exist_ok=True)
run = Path(tempfile.mkdtemp(prefix='login-', dir=artifacts))
# Clear hosted settings before importing Django or opening any connection.
os.environ.update(DATABASE_URL='', DJANGO_ENV='development', RENDER='false',
                  DJANGO_DEBUG='true', DJANGO_SETTINGS_MODULE='config.settings')
from django.conf import settings
settings.DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3',
                                'NAME': str(run / 'qa.sqlite3')}}
settings.ALLOWED_HOSTS = ['127.0.0.1', 'localhost']
assert not settings.IS_PRODUCTION and not os.environ['DATABASE_URL']
assert settings.DATABASES['default']['ENGINE'] == 'django.db.backends.sqlite3'
assert Path(settings.DATABASES['default']['NAME']).parent == run
import django
django.setup()
from django.contrib.auth.models import User, Group
from django.contrib.staticfiles.handlers import StaticFilesHandler
from django.core.handlers.wsgi import WSGIHandler
from django.core.management import call_command
from django.db import connections

call_command('migrate', verbosity=0)
DUMMY_PASSWORD = 'Dummy-only!42'
user = User.objects.create_user('qa_login', password=DUMMY_PASSWORD)
user.groups.add(Group.objects.get(name='Manager'))
results, requests = [], []
server = browser = process = None
no_javascript = False


class QuietHandler(WSGIRequestHandler):
    def log_message(self, *args):
        pass


application = StaticFilesHandler(WSGIHandler())
ERROR_MONITOR = b'''<script>
window.qaErrors = [];
window.addEventListener('error', event => window.qaErrors.push(event.message));
window.addEventListener('unhandledrejection', event => window.qaErrors.push(String(event.reason)));
const originalConsoleError = console.error;
console.error = (...args) => { window.qaErrors.push(args.map(String).join(' ')); originalConsoleError(...args); };
</script>'''


def instrumented_app(environ, start_response):
    requests.append((environ['REQUEST_METHOD'], environ['PATH_INFO']))
    if environ['PATH_INFO'] == '/qa-mobile/':
        # Firefox has a minimum top-level window width. An iframe provides a real
        # 375 CSS-pixel browsing viewport with the same media queries and input.
        body = b'<html><body style="margin:0"><iframe src="/login/" style="border:0;width:375px;height:1000px" title="Mobile login QA"></iframe></body></html>'
        start_response('200 OK', [('Content-Type', 'text/html'), ('Content-Length', str(len(body)))])
        return [body]

    def headers(status, values, exc_info=None):
        if environ.get('HTTP_REFERER', '').endswith('/qa-mobile/'):
            # Allow only this local QA embedding; production headers are unchanged.
            values = [(k, v) for k, v in values if k.lower() != 'x-frame-options']
        if no_javascript:
            values.append(('Content-Security-Policy', "script-src 'none'"))
        # Only the QA response receives an error monitor, before deferred app.js.
        if status.startswith('200') and environ['PATH_INFO'] == '/login/' and not no_javascript:
            values = [(k, str(int(v) + len(ERROR_MONITOR)) if k.lower() == 'content-length' else v)
                      for k, v in values]
        return start_response(status, values, exc_info)

    response = application(environ, headers)
    if environ['PATH_INFO'] == '/login/' and not no_javascript:
        try:
            return [b''.join(response).replace(b'</head>', ERROR_MONITOR + b'</head>', 1)]
        finally:
            if hasattr(response, 'close'):
                response.close()
    return response


def record(name):
    results.append({'scenario': name, 'status': 'PASS'})
    print('PASS:', name, flush=True)


def key(value):
    browser.command('WebDriver:PerformActions', {'actions': [{
        'type': 'key', 'id': 'keyboard', 'actions': [
            {'type': 'keyDown', 'value': value}, {'type': 'keyUp', 'value': value},
        ],
    }]})


def state(visible):
    assert browser.execute('return window.qaErrors;') == []
    assert browser.execute('''
      const input = document.querySelector('#id_password');
      const button = document.querySelector('.password-toggle');
      const visible = arguments[0];
      return input.type === (visible ? 'text' : 'password') &&
        input.value === arguments[1] && !button.hidden &&
        button.getAttribute('aria-label') === (visible ? 'Hide password' : 'Show password') &&
        button.querySelector('[data-password-show]').hidden === visible &&
        button.querySelector('[data-password-hide]').hidden === !visible;
    ''', visible, DUMMY_PASSWORD)


try:
    server = make_server('127.0.0.1', 0, instrumented_app, handler_class=QuietHandler)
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
    (profile / 'user.js').write_text('\n'.join(
        f'user_pref({json.dumps(k)}, {json.dumps(v)});' for k, v in prefs.items()))
    with (run / 'firefox.log').open('w') as log:
        process = subprocess.Popen(['firefox', '--headless', '--no-remote', '--marionette',
                                    '--profile', str(profile)], stdout=log, stderr=log)
    browser = Firefox(port, process)

    for width in (1920, 1366, 768, 375):
        browser.command('WebDriver:SetWindowRect', {'width': width, 'height': 1000})
        browser.navigate(base + '/login/')
        # Adjust outer width if browser chrome imposes an inner/outer difference.
        inner = browser.execute('return innerWidth;')
        if inner != width:
            browser.command('WebDriver:SetWindowRect', {'width': width + width - inner, 'height': 1000})
        if width == 375 and browser.execute('return innerWidth;') != width:
            browser.navigate(base + '/qa-mobile/')
            frame = browser.command('WebDriver:FindElement', {'using': 'css selector', 'value': 'iframe'})
            browser.command('WebDriver:SwitchToFrame', {'element': frame['element-6066-11e4-a52e-4f735466cecf']})
        assert browser.execute('return innerWidth;') == width
        browser.wait("document.querySelector('#id_password') && !document.querySelector('.password-toggle').hidden")
        browser.fill('#id_password', DUMMY_PASSWORD)
        state(False)
        browser.execute('''window.qaSubmits = 0;
          document.querySelector('.login-card form').addEventListener('submit', () => window.qaSubmits++);''')
        count = len(requests)
        browser.screenshot(run / f'login-{width}-masked.png')
        for visible in (True, False, True, False, True):
            browser.click('.password-toggle')
            state(visible)
        browser.screenshot(run / f'login-{width}-visible.png')
        browser.click('.password-toggle')
        state(False)
        assert browser.execute('return window.qaSubmits;') == 0
        assert len(requests) == count, 'Toggle caused a network request'
        geometry = browser.execute('''
          const input = document.querySelector('#id_password');
          const button = document.querySelector('.password-toggle');
          const i = input.getBoundingClientRect(), b = button.getBoundingClientRect();
          return b.width >= 44 && b.height >= 44 && b.right <= i.right &&
            b.left >= i.left && Math.abs((b.top + b.bottom - i.top - i.bottom) / 2) < 1 &&
            parseFloat(getComputedStyle(input).paddingRight) >= i.right - b.left &&
            document.documentElement.scrollWidth <= innerWidth;
        ''')
        assert geometry, 'Touch target, alignment, padding or overflow failed'
        browser.fill('#id_password', DUMMY_PASSWORD)
        key('\ue004')  # Tab from password to toggle.
        assert browser.execute("return document.activeElement.matches('.password-toggle');")
        assert browser.execute("return getComputedStyle(document.activeElement).outlineStyle !== 'none';")
        browser.screenshot(run / f'login-{width}-focus.png')
        key('\ue007')  # Enter on the real button.
        state(True)
        key(' ')
        state(False)
        assert browser.execute('return window.qaSubmits;') == 0
        key('\ue004')
        assert browser.execute("return document.activeElement.matches('button[type=submit]');")
        record(f'{width}px: repeated toggles, unchanged value, icons/labels, no submission/network, Tab/Enter/Space, touch sizing and layout')

    browser.command('WebDriver:SwitchToFrame', {'id': None})
    browser.navigate(base + '/login/')
    browser.click('.password-toggle')
    browser.command('WebDriver:Refresh')
    assert browser.execute("return document.querySelector('#id_password').type;") == 'password'
    browser.fill('#id_password', DUMMY_PASSWORD)
    state(False)
    browser.click('.password-toggle')
    browser.execute("window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted: true}));")
    state(False)
    record('Fresh load and restored-page event reset visibility')

    browser.fill('#id_username', 'qa_missing')
    browser.fill('#id_password', DUMMY_PASSWORD)
    key('\ue007')
    browser.wait("document.querySelector('[role=alert]')")
    assert 'Please enter a correct username and password' in browser.text()
    assert browser.execute("return document.querySelector('#id_password').type;") == 'password'
    browser.screenshot(run / 'login-invalid.png')
    record('Enter submits invalid login and displays Django errors')

    for visible in (False, True):
        browser.navigate(base + '/login/?next=/products/')
        browser.fill('#id_username', 'qa_login')
        browser.fill('#id_password', DUMMY_PASSWORD)
        if visible:
            browser.click('.password-toggle')
            browser.click('#id_password')
        key('\ue007')
        browser.wait("location.pathname === '/products/'")
        browser.click('form[action="/logout/"] button')
        record(f'Valid login via Enter with password {"visible" if visible else "masked"}, next redirect and logout')

    assert browser.execute('return window.qaErrors;') == []
    record('No application JavaScript console errors')

    no_javascript = True
    browser.navigate(base + '/login/?next=/products/')
    assert browser.execute("return document.querySelector('.password-toggle').hidden;")
    assert browser.execute("return document.querySelector('#id_password').type;") == 'password'
    browser.fill('#id_username', 'qa_login')
    browser.fill('#id_password', DUMMY_PASSWORD)
    browser.screenshot(run / 'login-no-javascript.png')
    key('\ue007')
    browser.wait("location.pathname === '/products/'")
    record('Scripts blocked: toggle hidden, password masked, real login succeeds')
except Exception:
    results.append({'scenario': 'Browser execution', 'status': 'FAIL'})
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
            process.kill()
            process.wait()
    if server:
        server.shutdown()
        server.server_close()
    connections.close_all()
    (run / 'results.json').write_text(json.dumps(results, indent=2))
    print('Evidence:', run.relative_to(ROOT), flush=True)
