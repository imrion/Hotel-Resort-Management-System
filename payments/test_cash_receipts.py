from datetime import date
from decimal import Decimal
from uuid import uuid4

from django.test import TestCase
from django.urls import reverse
from django.core.exceptions import ValidationError
from django.utils import timezone

from accounts.models import User
from bookings.models import Booking, CheckoutRequest, Stay
from bookings.workflows import complete_checkout, inspect_checkout_room, verify_checkout_payment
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

    def test_pending_cash_is_displayed_separately_and_rejection_does_not_credit(self):
        self.submit('50.00')
        entry = PaymentTransaction.objects.get()
        response = self.client.get(reverse('admin_bill_list'))
        self.assertEqual(response.context['bookings'][0].pending_cash_amount, Decimal('50.00'))
        self.assertContains(response, 'data-pending="50.00"')
        verify_payment_transaction(transaction_id=entry.pk, staff_user=self.admin, accepted=False)
        response = self.client.get(reverse('admin_bill_list'))
        booking = response.context['bookings'][0]
        self.assertEqual(booking.pending_cash_amount, Decimal('0.00'))
        self.assertEqual(booking.folio['net_paid_total'], Decimal('0.00'))
        self.assertEqual(booking.folio['balance_due'], Decimal('200.00'))

    def test_changed_folio_rejects_excess_cash_at_review(self):
        self.submit('200.00')
        entry = PaymentTransaction.objects.get()
        self.booking.nightly_rate_snapshot = Decimal('75.00')
        self.booking.save(update_fields=('nightly_rate_snapshot',))
        with self.assertRaises(ValidationError):
            verify_payment_transaction(transaction_id=entry.pk, staff_user=self.admin, accepted=True)
        entry.refresh_from_db()
        self.assertEqual(entry.status, PaymentTransaction.Status.PENDING)
        self.assertEqual(calculate_booking_folio(self.booking)['balance_due'], Decimal('150.00'))

    def test_checkout_requires_verified_full_cash_payment(self):
        self.booking.status = Booking.Status.CONFIRMED
        self.booking.save(update_fields=('status',))
        stay = Stay.objects.create(
            booking=self.booking, segment_start_date=self.booking.check_in,
            segment_end_date=self.booking.check_out, status=Stay.Status.CHECKED_IN,
            actual_check_in_at=timezone.now(), checked_in_by=self.admin,
            identity_verified_at=timezone.now(), identity_verified_by=self.admin,
        )
        checkout = CheckoutRequest.objects.create(stay=stay, status=CheckoutRequest.Status.BILL_REVIEWED)
        self.submit('50.00')
        first = PaymentTransaction.objects.get()
        with self.assertRaises(ValidationError):
            verify_checkout_payment(checkout_request_id=checkout.pk, staff_user=self.admin)
        verify_payment_transaction(transaction_id=first.pk, staff_user=self.admin, accepted=True)
        with self.assertRaises(ValidationError):
            verify_checkout_payment(checkout_request_id=checkout.pk, staff_user=self.admin)
        self.submit('150.00')
        second = PaymentTransaction.objects.exclude(pk=first.pk).get()
        verify_payment_transaction(transaction_id=second.pk, staff_user=self.admin, accepted=True)
        verify_checkout_payment(checkout_request_id=checkout.pk, staff_user=self.admin)
        inspect_checkout_room(checkout_request_id=checkout.pk, staff_user=self.admin, passed=True)
        complete_checkout(checkout_request_id=checkout.pk, staff_user=self.admin)
        stay.refresh_from_db()
        self.assertEqual(stay.status, Stay.Status.CHECKED_OUT)
        self.assertEqual(calculate_booking_folio(self.booking)['balance_due'], Decimal('0.00'))
