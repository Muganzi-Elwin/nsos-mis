from decimal import Decimal
from django.contrib.auth.models import Group, User
from django.test import TestCase
from mis.models import Category, Product, Supplier
from mis.roles import provision_roles


class MisTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        provision_roles()
        cls.manager = User.objects.create_user('testmanager', password='Test-Only-Password!')
        cls.cashier = User.objects.create_user('testcashier', password='Test-Only-Password!')
        cls.storekeeper = User.objects.create_user('teststorekeeper', password='Test-Only-Password!')
        cls.other_cashier = User.objects.create_user('othercashier')
        for user, role in [(cls.manager, 'Manager'), (cls.cashier, 'Cashier'),
                           (cls.storekeeper, 'Storekeeper'), (cls.other_cashier, 'Cashier')]:
            user.groups.add(Group.objects.get(name=role))
        cls.category = Category.objects.create(name='Stationery')
        cls.product = Product.objects.create(category=cls.category, code='PEN', name='Pen',
            selling_price=Decimal('1000.00'), opening_stock=10, reorder_level=5)
        cls.second = Product.objects.create(category=cls.category, code='BOOK', name='Book',
            selling_price=Decimal('2500.00'), opening_stock=20, reorder_level=5)
        cls.supplier = Supplier.objects.create(name='Demo supplier')

    def sale_data(self, lines=None):
        lines = lines or [(self.product.pk, 2), (self.second.pk, 3)]
        data = {'items-TOTAL_FORMS': str(len(lines)), 'items-INITIAL_FORMS': '0',
                'items-MIN_NUM_FORMS': '1', 'items-MAX_NUM_FORMS': '100'}
        for index, (product_id, quantity) in enumerate(lines):
            data[f'items-{index}-product'] = str(product_id)
            data[f'items-{index}-quantity'] = str(quantity)
        return data
