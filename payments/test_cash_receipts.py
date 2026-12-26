from datetime import date
from decimal import Decimal
from uuid import uuid4

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from bookings.models import Booking
from payments.billing import calculate_booking_folio
from payments.models import PaymentTransaction
from payments.services import verify_payment_transaction
from rooms.models import Room


class CashReceiptTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('cash-admin@example.com', 'test-password')
        self.customer = User.objects.create_user('cash-guest@example.com', 'test-password')
        self.room = Room.objects.create(room_number='C-101', nightly_rate='100.00', capacity=2)
        self.booking = Booking.objects.create(
            customer=self.customer, room=self.room, check_in=date(2027, 6, 10),
            check_out=date(2027, 6, 12), guest_count=1, nightly_rate_snapshot='100.00',
        )
        self.url = reverse('admin_cash_receipt')
        self.client.force_login(self.admin)

    def submit(self, amount, **overrides):
        data = {
            'booking': self.booking.pk, 'amount': amount, 'transaction_type': 'FINAL_BILL',
            'idempotency_key': str(uuid4()), 'reference': '',
        }
        data.update(overrides)
        return self.client.post(self.url, data)

    def test_customer_cannot_record_cash(self):
        self.client.force_login(self.customer)
        response = self.submit('50.00')
        self.assertIn(response.status_code, (302, 403))
        self.assertFalse(PaymentTransaction.objects.exists())

    def test_partial_full_and_verified_folio(self):
        self.submit('50.00')
        first = PaymentTransaction.objects.get()
        self.assertEqual(first.status, PaymentTransaction.Status.PENDING)
        self.assertEqual(first.method, PaymentTransaction.Method.CASH)
        self.assertEqual(calculate_booking_folio(self.booking)['balance_due'], Decimal('200.00'))
        self.submit('150.00')
        second = PaymentTransaction.objects.exclude(pk=first.pk).get()
        self.submit('0.01')
        self.assertEqual(PaymentTransaction.objects.count(), 2)
        for entry in (first, second):
            verify_payment_transaction(transaction_id=entry.pk, staff_user=self.admin, accepted=True)
        folio = calculate_booking_folio(self.booking)
        self.assertEqual(folio['net_paid_total'], Decimal('200.00'))
        self.assertEqual(folio['balance_due'], Decimal('0.00'))

    def test_excessive_and_invalid_amounts(self):
        for amount in ('0', '-1', '200.01', 'invalid'):
            self.submit(amount)
        self.assertFalse(PaymentTransaction.objects.exists())

    def test_repeated_submission_and_duplicate_reference(self):
        key = str(uuid4())
        self.submit('40.00', idempotency_key=key)
        self.submit('40.00', idempotency_key=key)
        self.submit('30.00', reference='RECEIPT-1')
        self.submit('30.00', reference='receipt-1')
        self.submit('31.00', reference='RECEIPT-1')
        self.assertEqual(PaymentTransaction.objects.count(), 2)

    def test_form_and_redirect_refresh_folio(self):
        response = self.client.get(reverse('admin_bill_list'))
        self.assertContains(response, self.url)
        response = self.submit('200.00', transaction_type='ADVANCE')
        self.assertEqual(response.status_code, 302)
        response = self.client.get(response.url)
        self.assertContains(response, 'Pending verification')
        self.assertEqual(response.context['bookings'][0].folio['balance_due'], Decimal('200.00'))
