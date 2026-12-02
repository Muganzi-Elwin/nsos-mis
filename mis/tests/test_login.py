from html.parser import HTMLParser

from django import forms
from django.contrib.auth.models import User
from django.template.loader import render_to_string
from django.test import TestCase


class ElementParser(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.elements = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        self.elements.append((tag, dict(attrs)))


class LoginTests(TestCase):
    def assert_password_control(self, response):
        elements = ElementParser(response.content.decode()).elements
        password, = [attrs for tag, attrs in elements
                     if tag == 'input' and attrs.get('name') == 'password']
        toggle, = [attrs for tag, attrs in elements
                   if tag == 'button' and attrs.get('class') == 'password-toggle']
        self.assertEqual(password['type'], 'password')
        self.assertNotIn('value', password)
        self.assertEqual(toggle['type'], 'button')
        self.assertEqual(toggle['aria-label'], 'Show password')
        self.assertEqual(toggle['aria-controls'], password['id'])
        self.assertIn('hidden', toggle)
        self.assertContains(response, 'csrfmiddlewaretoken')

    def test_login_defaults_to_masked_with_progressive_enhancement(self):
        self.assert_password_control(self.client.get('/login/'))

    def test_invalid_login_retains_errors_and_masked_control(self):
        response = self.client.post('/login/', {'username': 'missing', 'password': 'Dummy-only!42'})
        self.assertContains(response, 'role="alert"')
        self.assertNotContains(response, 'Dummy-only!42')
        self.assert_password_control(response)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_valid_login_preserves_next_destination(self):
        user = User.objects.create_user('login-test', password='Dummy-only!42')
        response = self.client.post('/login/', {
            'username': user.username, 'password': 'Dummy-only!42', 'next': '/products/',
        })
        self.assertRedirects(response, '/products/', fetch_redirect_response=False)
        self.assertEqual(self.client.session['_auth_user_id'], str(user.pk))

    def test_other_password_forms_do_not_receive_toggle(self):
        class PasswordForm(forms.Form):
            password = forms.CharField(widget=forms.PasswordInput)

        html = render_to_string('mis/fields.html', {'form': PasswordForm()})
        self.assertIn('type="password"', html)
        self.assertNotIn('data-login-password', html)
        self.assertNotIn('password-toggle', html)
