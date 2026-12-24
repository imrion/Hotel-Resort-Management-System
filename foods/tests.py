from django.test import TestCase
from django.urls import reverse
from django.db import IntegrityError, transaction
from datetime import date

from accounts.models import User
from bookings.models import Booking, Stay
from rooms.models import Room

from .models import Food, FoodOrder, FoodOrderItem


class FoodModelTests(TestCase):
    def test_food_defaults_to_available(self):
        food = Food.objects.create(name='Tea', price='80.00')

        self.assertTrue(food.is_available)

    def test_food_price_cannot_be_negative(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Food.objects.create(name='Invalid item', price='-1.00')

    def test_food_order_ownership_flows_through_stay_booking_customer(self):
        guest = User.objects.create_user('guest@example.com', 'safe-test-password')
        room = Room.objects.create(room_number='F-101', nightly_rate='100.00', capacity=2)
        booking = Booking.objects.create(
            customer=guest, room=room, check_in=date(2026, 12, 20),
            check_out=date(2026, 12, 22), guest_count=1, nightly_rate_snapshot='100.00',
        )
        stay = Stay.objects.create(
            booking=booking, segment_start_date=booking.check_in, segment_end_date=booking.check_out,
        )
        food = Food.objects.create(name='Tea', price='80.00')
        order = FoodOrder.objects.create(stay=stay)
        FoodOrderItem.objects.create(
            order=order, food=food, quantity=2, unit_price_snapshot='75.00',
        )

        self.assertEqual(order.stay.booking.customer, guest)
        self.assertEqual(order.items.get().unit_price_snapshot, food.order_items.get().unit_price_snapshot)

    def test_food_order_item_quantity_and_price_are_constrained(self):
        food = Food.objects.create(name='Coffee', price='90.00')
        guest = User.objects.create_user('guest@example.com', 'safe-test-password')
        room = Room.objects.create(room_number='F-102', nightly_rate='100.00', capacity=2)
        booking = Booking.objects.create(
            customer=guest, room=room, check_in=date(2026, 12, 20),
            check_out=date(2026, 12, 22), guest_count=1, nightly_rate_snapshot='100.00',
        )
        stay = Stay.objects.create(
            booking=booking, segment_start_date=booking.check_in, segment_end_date=booking.check_out,
        )
        order = FoodOrder.objects.create(stay=stay)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                FoodOrderItem.objects.create(
                    order=order, food=food, quantity=0, unit_price_snapshot='90.00',
                )


class PublicFoodMenuTests(TestCase):
    def test_admin_changes_are_reflected_on_public_menu(self):
        admin = User.objects.create_superuser(
            email='food-admin@example.com', password='test-password',
        )
        self.client.force_login(admin)
        data = {
            'name': 'Garden Soup',
            'category': 'Soup',
            'description': 'Seasonal vegetables',
            'price': '250.00',
            'is_available': 'on',
        }
        response = self.client.post(reverse('admin:foods_food_add'), data)
        self.assertEqual(response.status_code, 302)
        food = Food.objects.get(name='Garden Soup')
        menu = reverse('food_menu')
        self.assertContains(self.client.get(menu), 'Garden Soup')
        self.assertContains(self.client.get(menu, {'category': 'Soup'}), 'Garden Soup')
        self.assertNotContains(self.client.get(menu, {'category': 'Dessert'}), 'Garden Soup')

        data.update(name='Seasonal Soup', price='325.00')
        response = self.client.post(reverse('admin:foods_food_change', args=[food.pk]), data)
        self.assertEqual(response.status_code, 302)
        self.assertContains(self.client.get(menu), 'Seasonal Soup')
        self.assertContains(self.client.get(menu), '325')

        data.pop('is_available')
        response = self.client.post(reverse('admin:foods_food_change', args=[food.pk]), data)
        self.assertEqual(response.status_code, 302)
        response = self.client.get(menu)
        self.assertNotContains(response, 'Seasonal Soup')
        self.assertContains(response, 'No dishes available')
