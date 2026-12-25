from datetime import date

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from bookings.models import Booking, Stay, BookingFood, BookingService
from foods.models import Food, FoodOrder, FoodOrderItem
from payments.models import PaymentTransaction
from rooms.models import Room
from services.models import Service, ServiceRequest


class GuestBillTests(TestCase):
    def setUp(self):
        self.guest = User.objects.create_user('bill@example.com', 'test-password')
        self.other = User.objects.create_user('other-bill@example.com', 'test-password')
        self.room = Room.objects.create(room_number='GB-101', nightly_rate='100.00', capacity=2)
        self.booking = self.make_booking(self.guest)
        self.other_booking = self.make_booking(self.other)
        self.stay = self.make_stay(self.booking)
        self.other_stay = self.make_stay(self.other_booking)
        self.url = reverse('bill_detail')

    def make_booking(self, customer):
        return Booking.objects.create(
            customer=customer, room=self.room, check_in=date(2026, 12, 20),
            check_out=date(2026, 12, 22), guest_count=1,
            nightly_rate_snapshot='100.00', status=Booking.Status.CONFIRMED,
        )

    def make_stay(self, booking):
        return Stay.objects.create(
            booking=booking, segment_start_date=booking.check_in,
            segment_end_date=booking.check_out, status=Stay.Status.CHECKED_IN,
            actual_check_in_at=timezone.now(), checked_in_by=self.guest,
            identity_verified_at=timezone.now(), identity_verified_by=self.guest,
        )

    def test_login_role_and_owned_eligible_stay(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.client.force_login(self.guest)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(self.client.get(self.url, {'stay': self.other_stay.pk}).status_code, 404)
        self.client.force_login(User.objects.create_superuser('bill-admin@example.com', 'test-password'))
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_no_eligible_stay_redirects(self):
        customer = User.objects.create_user('no-stay@example.com', 'test-password')
        self.make_booking(customer)
        self.client.force_login(customer)
        self.assertRedirects(self.client.get(self.url), reverse('my_bookings'))

    def test_selecting_another_owned_stay_changes_the_folio(self):
        second_booking = self.make_booking(self.guest)
        second_stay = self.make_stay(second_booking)
        self.client.force_login(self.guest)
        response = self.client.get(self.url, {'stay': second_stay.pk})
        self.assertEqual(response.context['active_stay'], second_stay)
        self.assertEqual(response.context['booking'], second_booking)
        self.assertContains(response, 'Select Stay')

    def test_charge_lines_and_booking_payment_history(self):
        food = Food.objects.create(name='Rice', price='10.00')
        service = Service.objects.create(name='Laundry', price='20.00')
        BookingFood.objects.create(booking=self.booking, food=food, quantity=1, unit_price_snapshot='10.00')
        BookingService.objects.create(booking=self.booking, service=service, quantity=1, unit_price_snapshot='20.00')
        order = FoodOrder.objects.create(stay=self.stay, status=FoodOrder.Status.DELIVERED)
        FoodOrderItem.objects.create(order=order, food=food, quantity=2, unit_price_snapshot='10.00')
        ServiceRequest.objects.create(stay=self.stay, service=service, quantity=1,
                                      unit_price_snapshot='20.00', status=ServiceRequest.Status.COMPLETED)
        entry = PaymentTransaction.objects.create(
            booking=self.booking, transaction_type=PaymentTransaction.TransactionType.ADVANCE,
            amount='50.00', method=PaymentTransaction.Method.CASH,
            status=PaymentTransaction.Status.PAID, verified_by=self.guest, verified_at=timezone.now(),
        )
        PaymentTransaction.objects.create(
            booking=self.other_booking, transaction_type=PaymentTransaction.TransactionType.ADVANCE,
            amount='99.00', method=PaymentTransaction.Method.CASH,
        )
        self.client.force_login(self.guest)
        response = self.client.get(self.url, {'stay': self.stay.pk})
        self.assertEqual(response.context['folio']['gross_total'], 270)
        self.assertEqual(response.context['folio']['balance_due'], 220)
        self.assertEqual(len(response.context['charge_lines']), 5)
        self.assertEqual(list(response.context['transactions']), [entry])
        self.assertContains(response, 'Booking-level folio')
        self.assertNotContains(response, 'data-preview-folio')
