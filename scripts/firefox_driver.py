"""Small test-only client for Firefox's built-in Marionette protocol.

No application dependency. Only connects to the loopback Firefox process started
by the isolated QA runner. Browser actions run against the actual served pages.
"""
import base64
import json
import socket
import time


class Firefox:
    def __init__(self, port, process):
        deadline = time.monotonic() + 30
        while True:
            try:
                self.socket = socket.create_connection(('127.0.0.1', port), timeout=2)
                break
            except OSError:
                if process.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError('QA Firefox did not start')
                time.sleep(.2)
        self.socket.settimeout(30)
        self.message_id = 0
        self.read()
        self.command('WebDriver:NewSession', {'capabilities': {'alwaysMatch': {'acceptInsecureCerts': True}}})

    def read(self):
        header = b''
        while not header.endswith(b':'):
            chunk = self.socket.recv(1)
            if not chunk:
                raise RuntimeError('Firefox disconnected')
            header += chunk
        remaining = int(header[:-1])
        data = b''
        while remaining:
            chunk = self.socket.recv(remaining)
            if not chunk:
                raise RuntimeError('Firefox disconnected')
            data += chunk
            remaining -= len(chunk)
        return json.loads(data)

    def command(self, name, parameters=None):
        self.message_id += 1
        data = json.dumps([0, self.message_id, name, parameters or {}]).encode()
        self.socket.sendall(str(len(data)).encode() + b':' + data)
        response = self.read()
        if response[2]:
            raise RuntimeError(f'Firefox command {name}: {response[2].get("error", "failed")}')
        result = response[3]
        return result.get('value') if isinstance(result, dict) and 'value' in result else result

    def navigate(self, url):
        self.command('WebDriver:Navigate', {'url': url})

    def execute(self, script, *args):
        return self.command('WebDriver:ExecuteScript', {'script': script, 'args': list(args),
                            'newSandbox': True, 'sandbox': None})

    def fill(self, selector, value):
        self.execute('const e=document.querySelector(arguments[0]); e.focus(); e.value=arguments[1]; e.dispatchEvent(new Event("input",{bubbles:true})); e.dispatchEvent(new Event("change",{bubbles:true}));', selector, str(value))

    def click(self, selector):
        element = self.command('WebDriver:FindElement', {'using': 'css selector', 'value': selector})
        self.command('WebDriver:ElementClick', {'id': element['element-6066-11e4-a52e-4f735466cecf']})

    def wait(self, expression, seconds=10):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if self.execute('return Boolean(' + expression + ');'):
                return
            time.sleep(.1)
        raise AssertionError('Browser did not reach expected state: ' + expression)

    def text(self):
        return self.execute('return document.body.innerText;')

    def screenshot(self, path):
        encoded = self.command('WebDriver:TakeScreenshot', {'id': None, 'highlights': [], 'full': True})
        path.write_bytes(base64.b64decode(encoded))

    def close(self):
        self.socket.close()
