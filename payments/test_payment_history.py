from datetime import date

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from bookings.models import Booking, Stay
from payments.models import PaymentTransaction
from rooms.models import Room


class PaymentHistoryTests(TestCase):
    def setUp(self):
        self.customer = User.objects.create_user('history@example.com', 'test-password')
        self.other = User.objects.create_user('other-history@example.com', 'test-password')
        self.room = Room.objects.create(room_number='H-101', nightly_rate='100.00', capacity=2)
        self.booking = self.make_booking(self.customer)
        self.other_booking = self.make_booking(self.other)
        self.stay = Stay.objects.create(
            booking=self.booking, segment_start_date=date(2026, 12, 20),
            segment_end_date=date(2026, 12, 22), status=Stay.Status.CHECKED_IN,
            checked_in_by=self.customer, actual_check_in_at=timezone.now(),
            identity_verified_by=self.customer, identity_verified_at=timezone.now(),
        )
        self.booking.status = Booking.Status.CONFIRMED
        self.booking.save(update_fields=['status'])
        self.entry = PaymentTransaction.objects.create(
            booking=self.booking, transaction_type=PaymentTransaction.TransactionType.ADVANCE,
            amount='50.00', method=PaymentTransaction.Method.CASH,
            status=PaymentTransaction.Status.PAID, verified_by=self.customer,
            verified_at=self.stay.created_at,
        )
        self.other_entry = PaymentTransaction.objects.create(
            booking=self.other_booking, transaction_type=PaymentTransaction.TransactionType.ADVANCE,
            amount='75.00', method=PaymentTransaction.Method.CASH,
        )
        self.url = reverse('payment_history')

    def make_booking(self, customer):
        return Booking.objects.create(
            customer=customer, room=self.room, check_in=date(2026, 12, 20),
            check_out=date(2026, 12, 22), guest_count=1, nightly_rate_snapshot='100.00',
        )

    def test_login_required_and_customer_role(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)
        admin = User.objects.create_superuser('admin-history@example.com', 'test-password')
        self.client.force_login(admin)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_history_and_folio_are_customer_scoped(self):
        self.client.force_login(self.customer)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['transactions']), [self.entry])
        self.assertEqual(response.context['active_stay'], self.stay)
        folio = response.context['bookings'][0].folio
        self.assertEqual(folio['gross_total'], 200)
        self.assertEqual(folio['verified_payments'], 50)
        self.assertEqual(folio['balance_due'], 150)
        self.assertContains(response, 'Final Stay Bill summary')

    def test_ineligible_stay_is_not_displayed(self):
        self.client.force_login(self.other)
        response = self.client.get(self.url)
        self.assertIsNone(response.context['active_stay'])
        self.assertNotContains(response, 'Final Stay Bill summary')
        self.assertEqual(self.client.get(self.url, {'stay': self.stay.pk}).status_code, 404)

    def test_pending_payment_does_not_reduce_due(self):
        PaymentTransaction.objects.create(
            booking=self.booking, transaction_type=PaymentTransaction.TransactionType.FINAL_BILL,
            amount='25.00', method=PaymentTransaction.Method.ONLINE,
        )
        self.client.force_login(self.customer)
        folio = self.client.get(self.url).context['bookings'][0].folio
        self.assertEqual(folio['balance_due'], 150)
