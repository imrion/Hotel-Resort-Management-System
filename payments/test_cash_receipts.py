from datetime import date
from decimal import Decimal
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import sqlite3
from unittest.mock import patch
from uuid import uuid4

from django.db import OperationalError, close_old_connections, connection
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.core.exceptions import ValidationError
from django.utils import timezone

from accounts.models import User
from bookings.models import Booking, CheckoutRequest, Stay
from bookings.workflows import complete_checkout, inspect_checkout_room, verify_checkout_payment
from payments.billing import calculate_booking_folio
from payments.models import PaymentTransaction
from payments.services import record_cash_receipt, record_payment, verify_payment_transaction
from rooms.models import Room


class CashReceiptTests(TransactionTestCase):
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
        key = overrides.get('idempotency_key', str(uuid4()))
        data = {
            'booking': self.booking.pk, 'amount': amount, 'transaction_type': 'FINAL_BILL',
            'idempotency_key': key, 'reference': '',
            'physical_receipt_number': overrides.get('reference') or str(key),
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

    def test_changed_reference_cannot_reuse_submission(self):
        key = str(uuid4())
        self.submit('40.00', idempotency_key=key, reference='CASH-1')
        self.submit('40.00', idempotency_key=key, reference='CASH-2')
        self.assertEqual(PaymentTransaction.objects.count(), 1)
        self.assertEqual(PaymentTransaction.objects.get().external_reference, 'CASH-1')

    def test_physical_number_required_and_unique_across_submissions(self):
        self.submit('40.00', physical_receipt_number='')
        self.assertFalse(PaymentTransaction.objects.exists())
        self.submit('40.00', physical_receipt_number='  RC-100  ', reference='first')
        self.submit('40.00', physical_receipt_number='rc-100', reference='changed')
        self.assertEqual(PaymentTransaction.objects.count(), 1)
        self.assertEqual(PaymentTransaction.objects.get().physical_receipt_number, 'RC-100')

    def test_distinct_partial_payments_can_have_equal_amounts(self):
        self.submit('40.00', reference='CASH-1')
        self.submit('40.00', reference='CASH-2')
        self.assertEqual(PaymentTransaction.objects.count(), 2)

    def test_busy_retry_rolls_back_before_repeating(self):
        calls = 0

        def busy_once(**kwargs):
            nonlocal calls
            calls += 1
            entry = record_payment(**kwargs)
            if calls == 1:
                cause = sqlite3.OperationalError('database is locked')
                cause.sqlite_errorcode = sqlite3.SQLITE_BUSY
                raise OperationalError('database is locked') from cause
            return entry

        with patch('payments.services.record_payment', side_effect=busy_once):
            record_cash_receipt(
                booking_id=self.booking.pk, amount=Decimal('40.00'),
                transaction_type=PaymentTransaction.TransactionType.FINAL_BILL,
                idempotency_key=uuid4(),
                physical_receipt_number=str(uuid4()),
            )
        self.assertEqual(calls, 2)
        self.assertEqual(PaymentTransaction.objects.count(), 1)

    def test_busy_retry_is_bounded(self):
        def always_busy(**kwargs):
            cause = sqlite3.OperationalError('database is locked')
            cause.sqlite_errorcode = sqlite3.SQLITE_BUSY
            raise OperationalError('database is locked') from cause

        with patch('payments.services.record_payment', side_effect=always_busy) as mocked:
            with self.assertRaises(OperationalError):
                record_cash_receipt(
                    booking_id=self.booking.pk, amount=Decimal('40.00'),
                    transaction_type=PaymentTransaction.TransactionType.FINAL_BILL,
                    idempotency_key=uuid4(),
                    physical_receipt_number=str(uuid4()),
                )
        self.assertEqual(mocked.call_count, 4)
        self.assertFalse(PaymentTransaction.objects.exists())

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


class ConcurrentCashReceiptTests(TransactionTestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('concurrent-admin@example.com', 'test-password')
        guest = User.objects.create_user('concurrent-guest@example.com', 'test-password')
        room = Room.objects.create(room_number='CC-101', nightly_rate='100.00', capacity=2)
        self.booking = Booking.objects.create(
            customer=guest, room=room, check_in=date(2027, 6, 10),
            check_out=date(2027, 6, 12), guest_count=1, nightly_rate_snapshot='100.00',
        )

    def run_concurrently(self, operations):
        barrier = Barrier(len(operations))

        def run(operation):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                operation()
                return 'success'
            except ValidationError:
                return 'rejected'
            except OperationalError as exc:
                if connection.vendor == 'sqlite' and 'locked' in str(exc).lower():
                    return 'database locked'
                raise
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=len(operations)) as executor:
            return list(executor.map(run, operations))

    def test_concurrent_creation_does_not_reserve_more_than_due(self):
        booking_id = self.booking.pk

        def create():
            record_cash_receipt(
                booking_id=booking_id, amount=Decimal('120.00'),
                transaction_type=PaymentTransaction.TransactionType.FINAL_BILL,
                idempotency_key=uuid4(),
                physical_receipt_number=str(uuid4()),
            )

        results = self.run_concurrently([create, create])
        self.assertEqual(results.count('success'), 1, results)
        self.assertEqual(PaymentTransaction.objects.count(), 1)
        self.assertEqual(calculate_booking_folio(self.booking)['balance_due'], Decimal('200.00'))

    def test_concurrent_verification_rechecks_remaining_due(self):
        entries = [
            record_payment(
                booking=self.booking, amount=Decimal('120.00'), method=PaymentTransaction.Method.CASH,
                transaction_type=PaymentTransaction.TransactionType.FINAL_BILL, idempotency_key=uuid4(),
                physical_receipt_number=str(uuid4()),
            ) for _ in range(2)
        ]
        admin_id = self.admin.pk

        def verify(entry_id):
            admin = User.objects.get(pk=admin_id)
            verify_payment_transaction(transaction_id=entry_id, staff_user=admin, accepted=True)

        results = self.run_concurrently([lambda: verify(entries[0].pk), lambda: verify(entries[1].pk)])
        self.assertEqual(results.count('success'), 1, results)
        self.assertEqual(PaymentTransaction.objects.filter(status=PaymentTransaction.Status.PAID).count(), 1)
        self.assertEqual(calculate_booking_folio(self.booking)['balance_due'], Decimal('80.00'))
