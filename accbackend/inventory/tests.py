from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from inventory.models import Item, PurchaseOrder, Supplier
from profiles.models import UserProfile


class PurchaseOrderApiTests(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='procurement',
            password='test-password',
        )
        profile = UserProfile.objects.get(user=self.user)
        profile.role = 'PROCUREMENT'
        profile.save(update_fields=('role', 'updated_at'))
        self.client.force_login(self.user)
        self.supplier = Supplier.objects.create(name='School Supplies Ltd')
        self.item = Item.objects.create(name='Exercise books', unit_of_measure='Box')

    def test_supplier_form_data_is_saved_by_inventory_api(self):
        response = self.client.post(
            '/api/inventory/suppliers/',
            {
                'name': 'Stationery Partners',
                'phone': '0712345678',
                'email': 'orders@example.test',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 201, response.data)
        supplier = Supplier.objects.get(pk=response.data['id'])
        self.assertEqual(supplier.name, 'Stationery Partners')
        self.assertEqual(supplier.phone, '0712345678')
        self.assertEqual(supplier.email, 'orders@example.test')
        self.assertTrue(supplier.is_active)

    def test_purchase_order_saves_lines_and_calculates_total(self):
        response = self.client.post(
            '/api/inventory/purchase-orders/',
            {
                'supplier': self.supplier.pk,
                'order_date': '2026-12-10',
                'lines': [
                    {
                        'item': self.item.pk,
                        'quantity': 5,
                        'unit_price': '120.00',
                    },
                ],
            },
            format='json',
        )

        self.assertEqual(response.status_code, 201, response.data)
        order = PurchaseOrder.objects.get(pk=response.data['id'])
        self.assertTrue(order.order_number.startswith('LPO-'))
        self.assertEqual(order.total_amount, Decimal('600.00'))
        self.assertEqual(order.lines.count(), 1)
        self.assertEqual(Decimal(str(response.data['lines'][0]['line_total'])), Decimal('600.00'))

    def test_purchase_order_rejects_duplicate_material_lines(self):
        response = self.client.post(
            '/api/inventory/purchase-orders/',
            {
                'supplier': self.supplier.pk,
                'order_date': date(2026, 12, 10).isoformat(),
                'lines': [
                    {'item': self.item.pk, 'quantity': 1, 'unit_price': '10.00'},
                    {'item': self.item.pk, 'quantity': 2, 'unit_price': '10.00'},
                ],
            },
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(PurchaseOrder.objects.count(), 0)

    def test_purchase_order_rejects_inactive_material(self):
        self.item.is_active = False
        self.item.save(update_fields=('is_active',))

        response = self.client.post(
            '/api/inventory/purchase-orders/',
            {
                'supplier': self.supplier.pk,
                'order_date': '2026-12-10',
                'lines': [{'item': self.item.pk, 'quantity': 1, 'unit_price': '10.00'}],
            },
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(PurchaseOrder.objects.count(), 0)
