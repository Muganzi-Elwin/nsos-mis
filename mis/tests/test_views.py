from decimal import Decimal
from django.contrib.auth.models import Group, Permission, User
from django.test import Client
from django.urls import reverse
from mis.models import Category, Product, Purchase, Sale, Supplier
from mis.services import complete_sale
from .base import MisTestCase


class AccessTests(MisTestCase):
    manager_pages = ['/dashboard/', '/reports/', '/categories/', '/categories/new/', '/suppliers/',
                     '/suppliers/new/', '/purchases/', '/purchases/new/', '/products/new/', '/users/', '/users/new/']

    def test_anonymous_redirects_to_login(self):
        for url in self.manager_pages + ['/products/', '/sales/', '/sales/new/']:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response.url.startswith('/login/?next='))

    def test_manager_can_render_all_management_pages(self):
        self.client.force_login(self.manager)
        for url in self.manager_pages + ['/products/', '/sales/', '/sales/new/',
            f'/products/{self.product.pk}/edit/', f'/categories/{self.category.pk}/edit/',
            f'/suppliers/{self.supplier.pk}/edit/', f'/users/{self.cashier.pk}/edit/', f'/users/{self.cashier.pk}/password/']:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_cashier_and_storekeeper_denied_manager_get_and_post(self):
        for user in (self.cashier, self.storekeeper):
            self.client.force_login(user)
            for url in self.manager_pages + [f'/products/{self.product.pk}/edit/',
                f'/categories/{self.category.pk}/edit/', f'/suppliers/{self.supplier.pk}/edit/',
                f'/users/{self.manager.pk}/edit/', f'/users/{self.manager.pk}/password/']:
                with self.subTest(user=user.username, url=url):
                    self.assertEqual(self.client.get(url).status_code, 403)
                    self.assertEqual(self.client.post(url, {}).status_code, 403)

    def test_storekeeper_only_inventory(self):
        self.client.force_login(self.storekeeper)
        self.assertEqual(self.client.get('/products/').status_code, 200)
        self.assertEqual(self.client.get('/products/?low=1').status_code, 200)
        for url in ('/sales/', '/sales/new/', '/sales/1/receipt/'):
            self.assertEqual(self.client.get(url).status_code, 403)
            self.assertEqual(self.client.post(url, self.sale_data()).status_code, 403)

    def test_cashier_own_history_and_receipt_only(self):
        own = complete_sale(user=self.cashier, lines=[{'product': self.product, 'quantity': 1}])
        other = complete_sale(user=self.other_cashier, lines=[{'product': self.second, 'quantity': 1}])
        self.client.force_login(self.cashier)
        response = self.client.get('/sales/')
        self.assertEqual(list(response.context['page_obj']), [own])
        self.assertEqual(self.client.get(reverse('receipt', args=[own.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('receipt', args=[other.pk])).status_code, 404)
        self.client.force_login(self.manager)
        self.assertEqual(self.client.get(reverse('receipt', args=[other.pk])).status_code, 200)

    def test_group_and_permission_both_required(self):
        unassigned = User.objects.create_user('unassigned')
        unassigned.user_permissions.add(Permission.objects.get(codename='view_product'))
        self.client.force_login(unassigned)
        self.assertEqual(self.client.get('/products/').status_code, 403)
        self.assertEqual(self.client.get('/').status_code, 403)
        Group.objects.get(name='Storekeeper').permissions.clear()
        self.client.force_login(self.storekeeper)
        self.assertEqual(self.client.get('/products/').status_code, 403)

    def test_home_redirects_by_role(self):
        for user, target in [(self.manager, '/dashboard/'), (self.cashier, '/products/'), (self.storekeeper, '/products/')]:
            self.client.force_login(user)
            self.assertRedirects(self.client.get('/'), target)

    def test_login_password_hashing_inactive_account_and_post_logout(self):
        self.assertNotEqual(self.cashier.password, 'Test-Only-Password!')
        self.assertTrue(self.cashier.check_password('Test-Only-Password!'))
        self.assertTrue(self.client.login(username='testcashier', password='Test-Only-Password!'))
        self.assertEqual(self.client.get('/logout/').status_code, 405)
        self.assertRedirects(self.client.post('/logout/'), '/login/')
        self.cashier.is_active = False; self.cashier.save()
        self.assertFalse(self.client.login(username='testcashier', password='Test-Only-Password!'))

    def test_csrf_required_for_mutations(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.cashier)
        self.assertEqual(client.post('/sales/new/', self.sale_data()).status_code, 403)
        response = client.get('/sales/new/')
        self.assertEqual(response.status_code, 200)
        token = client.cookies['csrftoken'].value
        self.assertEqual(client.post('/sales/new/', self.sale_data(), HTTP_X_CSRFTOKEN=token).status_code, 302)

    def test_no_django_admin_or_transaction_edit_delete_routes(self):
        sale = complete_sale(user=self.manager, lines=[{'product': self.product, 'quantity': 1}])
        self.client.force_login(self.manager)
        for url in ('/admin/', f'/sales/{sale.pk}/edit/', f'/sales/{sale.pk}/delete/', '/purchases/1/edit/', '/purchases/1/delete/', f'/products/{self.product.pk}/delete/'):
            self.assertEqual(self.client.post(url).status_code, 404)
        self.assertEqual(self.client.post(reverse('receipt', args=[sale.pk]), {'total_amount': '0'}).status_code, 405)
        sale.refresh_from_db()
        self.assertEqual(sale.total_amount, Decimal('1000'))


class WorkflowViewTests(MisTestCase):
    def test_product_creation_search_edit_and_deactivate(self):
        self.client.force_login(self.manager)
        data = {'code': 'a4', 'name': 'A4 Paper', 'category': self.category.pk,
                'selling_price': '22000.00', 'opening_stock': '12', 'reorder_level': '5', 'is_active': 'on'}
        self.assertRedirects(self.client.post('/products/new/', data), '/products/')
        product = Product.objects.get(code='A4')
        self.assertEqual(product.current_stock, 12)
        for query in ('A4', 'paper', 'Stationery'):
            response = self.client.get('/products/', {'q': query})
            self.assertContains(response, 'A4 Paper')
        data.update(name='A4 Copier Paper', opening_stock='999', current_stock='999', is_active='')
        self.assertRedirects(self.client.post(reverse('product_edit', args=[product.pk]), data), '/products/')
        product.refresh_from_db()
        self.assertEqual((product.opening_stock, product.current_stock), (12, 12))
        self.assertFalse(product.is_active)
        self.assertNotContains(self.client.get('/products/'), 'A4 Copier Paper')
        self.assertContains(self.client.get('/products/?status=inactive'), 'A4 Copier Paper')

    def test_product_form_rejects_invalid_data(self):
        self.client.force_login(self.manager)
        response = self.client.post('/products/new/', {'code': 'NEW', 'name': 'Bad', 'category': self.category.pk,
            'selling_price': '-1', 'opening_stock': '-1', 'reorder_level': '-1'})
        self.assertEqual(response.status_code, 200)
        for field in ('selling_price', 'opening_stock', 'reorder_level'):
            self.assertIn(field, response.context['form'].errors)
        self.assertFalse(Product.objects.filter(code='NEW').exists())

    def test_low_stock_includes_equal_threshold(self):
        Product.objects.filter(pk=self.product.pk).update(current_stock=5)
        self.client.force_login(self.storekeeper)
        response = self.client.get('/products/?low=1')
        self.assertEqual(list(response.context['page_obj']), [self.product])

    def test_category_and_supplier_management(self):
        self.client.force_login(self.manager)
        self.assertRedirects(self.client.post('/categories/new/', {'name': 'Paper'}), '/categories/')
        self.assertTrue(Category.objects.filter(name='Paper').exists())
        self.assertRedirects(self.client.post('/suppliers/new/', {'name': 'Nansana Demo', 'phone': '', 'address': 'Nansana'}), '/suppliers/')
        supplier = Supplier.objects.get(name='Nansana Demo')
        self.assertRedirects(self.client.post(reverse('supplier_edit', args=[supplier.pk]), {'name': 'Updated', 'phone': '', 'address': 'Kampala'}), '/suppliers/')
        supplier.refresh_from_db(); self.assertEqual(supplier.name, 'Updated')

    def test_sale_post_uses_server_prices_user_and_total_receipt_print(self):
        self.client.force_login(self.cashier)
        data = self.sale_data()
        data.update(total_amount='0', user=self.manager.pk, **{'items-0-unit_price': '0'})
        response = self.client.post('/sales/new/', data)
        sale = Sale.objects.get()
        self.assertRedirects(response, reverse('receipt', args=[sale.pk]))
        self.assertEqual(sale.user, self.cashier)
        self.assertEqual(sale.total_amount, Decimal('9500.00'))
        receipt = self.client.get(response.url)
        self.assertContains(receipt, '9,500.00')
        self.assertContains(receipt, 'Print receipt')
        self.assertContains(receipt, 'Pen')
        self.assertContains(receipt, 'Book')
        self.assertContains(receipt, 'UGX')

    def test_insufficient_stock_shows_message_and_preserves_data(self):
        self.client.force_login(self.cashier)
        response = self.client.post('/sales/new/', self.sale_data([(self.product.pk, 11)]))
        self.assertContains(response, 'Insufficient stock')
        self.assertFalse(Sale.objects.exists())
        self.product.refresh_from_db(); self.assertEqual(self.product.current_stock, 10)

    def test_duplicate_zero_missing_inactive_and_formset_limits(self):
        self.client.force_login(self.cashier)
        for lines in ([(self.product.pk, 1), (self.product.pk, 2)], [(self.product.pk, 0)], [(999999, 1)]):
            response = self.client.post('/sales/new/', self.sale_data(lines))
            self.assertEqual(response.status_code, 200)
            self.assertFalse(response.context['formset'].is_valid())
        data = self.sale_data(); data['items-TOTAL_FORMS'] = '101'
        response = self.client.post('/sales/new/', data)
        self.assertContains(response, 'at most 100')
        self.assertFalse(Sale.objects.exists())
        self.product.is_active = False; self.product.save()
        response = self.client.post('/sales/new/', self.sale_data([(self.product.pk, 1)]))
        self.assertFalse(response.context['formset'].is_valid())

    def test_omitted_line_and_empty_extra_rows(self):
        self.client.force_login(self.cashier)
        data = self.sale_data()
        data['items-1-DELETE'] = 'on'
        data['items-TOTAL_FORMS'] = '3'
        self.assertEqual(self.client.post('/sales/new/', data).status_code, 302)
        self.assertEqual(Sale.objects.get().items.count(), 1)

    def test_purchase_record_and_post_only_receipt(self):
        self.client.force_login(self.manager)
        data = self.sale_data()
        data.update(supplier=self.supplier.pk, **{'items-0-unit_cost': '500.00', 'items-1-unit_cost': '1700.00'})
        response = self.client.post('/purchases/new/', data)
        purchase = Purchase.objects.get()
        self.assertRedirects(response, reverse('purchase_detail', args=[purchase.pk]))
        self.product.refresh_from_db(); self.assertEqual(self.product.current_stock, 10)
        receive_url = reverse('purchase_receive', args=[purchase.pk])
        self.assertEqual(self.client.get(receive_url).status_code, 405)
        self.assertEqual(self.client.post(reverse('purchase_detail', args=[purchase.pk]), {}).status_code, 405)
        self.assertRedirects(self.client.post(receive_url), reverse('purchase_detail', args=[purchase.pk]))
        response = self.client.post(receive_url, follow=True)
        self.assertContains(response, 'already been received')
        self.product.refresh_from_db(); self.assertEqual(self.product.current_stock, 12)
        for user in (self.cashier, self.storekeeper):
            self.client.force_login(user)
            self.assertEqual(self.client.post(receive_url).status_code, 403)

    def test_user_creation_role_change_deactivation_and_password(self):
        self.client.force_login(self.manager)
        response = self.client.post('/users/new/', {'username': 'newcashier', 'role': 'Cashier',
            'password1': 'Strong-Local-Only-2026!', 'password2': 'Strong-Local-Only-2026!', 'is_superuser': 'on'})
        self.assertRedirects(response, '/users/')
        user = User.objects.get(username='newcashier')
        self.assertTrue(user.check_password('Strong-Local-Only-2026!'))
        self.assertFalse(user.is_superuser)
        self.assertEqual(list(user.groups.values_list('name', flat=True)), ['Cashier'])
        self.assertRedirects(self.client.post(reverse('user_edit', args=[user.pk]), {'role': 'Storekeeper', 'first_name': 'Demo'}), '/users/')
        user.refresh_from_db(); self.assertFalse(user.is_active)
        self.assertEqual(list(user.groups.values_list('name', flat=True)), ['Storekeeper'])
        self.assertRedirects(self.client.post(reverse('user_password', args=[user.pk]), {
            'new_password1': 'Changed-Local-Only-2026!', 'new_password2': 'Changed-Local-Only-2026!'}), '/users/')
        user.refresh_from_db(); self.assertTrue(user.check_password('Changed-Local-Only-2026!'))
        self.assertNotContains(self.client.get('/users/'), user.password)

    def test_manager_cannot_demote_self_or_edit_superuser(self):
        self.client.force_login(self.manager)
        response = self.client.post(reverse('user_edit', args=[self.manager.pk]), {'role': 'Cashier', 'is_active': 'on'})
        self.assertContains(response, 'cannot deactivate or demote')
        self.assertTrue(self.manager.groups.filter(name='Manager').exists())
        superuser = User.objects.create_superuser('root', password='Local-Only-Admin!')
        for route in ('user_edit', 'user_password'):
            self.assertEqual(self.client.get(reverse(route, args=[superuser.pk])).status_code, 403)

    def test_html_is_escaped(self):
        self.product.name = '<script>alert(1)</script>'; self.product.save()
        self.client.force_login(self.cashier)
        response = self.client.get('/products/')
        self.assertNotContains(response, '<script>alert(1)</script>')
        self.assertContains(response, '&lt;script&gt;')
