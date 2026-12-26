from datetime import date
import uuid

from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError
from django.test import TestCase

from accounts.models import User
from bookings.models import Booking
from payments.billing import calculate_booking_folio
from payments.models import PaymentTransaction
from payments.services import record_payment, record_refund, verify_payment_transaction
from rooms.models import Room


class BillingAndPaymentWorkflowTests(TestCase):
    def setUp(self):
        self.guest = User.objects.create_user('guest@example.com', 'safe-test-password')
        self.staff = User.objects.create_user(
            'staff@example.com', 'safe-test-password', is_staff=True, role=User.Role.ADMIN,
        )
        self.staff.user_permissions.add(Permission.objects.get(
            content_type__app_label='payments', codename='verify_payment_transaction',
        ))
        self.room = Room.objects.create(room_number='B-101', nightly_rate='100.00', capacity=2)
        self.booking = Booking.objects.create(
            customer=self.guest, room=self.room,
            check_in=date(2026, 12, 20), check_out=date(2026, 12, 22),
            guest_count=1, nightly_rate_snapshot='100.00',
        )

    def test_advance_payment_is_credited_only_after_staff_verification(self):
        entry = record_payment(
            booking=self.booking,
            amount='50.00',
            method=PaymentTransaction.Method.CARD,
            transaction_type=PaymentTransaction.TransactionType.ADVANCE,
            idempotency_key=uuid.uuid4(),
        )
        self.assertEqual(calculate_booking_folio(self.booking)['verified_payments'], 0)

        verify_payment_transaction(transaction_id=entry.pk, staff_user=self.staff, accepted=True)
        folio = calculate_booking_folio(self.booking)
        self.assertEqual(folio['verified_payments'], 50)
        self.assertEqual(folio['balance_due'], 150)

    def test_refund_after_completion_creates_outstanding_without_reopening_booking(self):
        original = record_payment(
            booking=self.booking,
            amount='200.00',
            method=PaymentTransaction.Method.CASH,
            transaction_type=PaymentTransaction.TransactionType.FINAL_BILL,
            physical_receipt_number='BILLING-1',
            idempotency_key=uuid.uuid4(),
        )
        verify_payment_transaction(transaction_id=original.pk, staff_user=self.staff, accepted=True)
        self.booking.status = Booking.Status.COMPLETED
        self.booking.save(update_fields=('status', 'updated_at'))

        refund = record_refund(
            original_transaction=original,
            amount='50.00',
            method=PaymentTransaction.Method.CASH,
            physical_receipt_number='REFUND-1',
            idempotency_key=uuid.uuid4(),
        )
        verify_payment_transaction(transaction_id=refund.pk, staff_user=self.staff, accepted=True)

        self.booking.refresh_from_db()
        folio = calculate_booking_folio(self.booking)
        self.assertEqual(folio['verified_refunds'], 50)
        self.assertEqual(folio['balance_due'], 50)
        self.assertEqual(self.booking.status, Booking.Status.COMPLETED)
        self.assertEqual(self.booking.financial_status, Booking.FinancialStatus.OUTSTANDING)

    def test_refunds_cannot_exceed_original_payment(self):
        original = record_payment(
            booking=self.booking,
            amount='100.00',
            method=PaymentTransaction.Method.CASH,
            transaction_type=PaymentTransaction.TransactionType.ADVANCE,
            physical_receipt_number='BILLING-2',
            idempotency_key=uuid.uuid4(),
        )
        verify_payment_transaction(transaction_id=original.pk, staff_user=self.staff, accepted=True)
        record_refund(
            original_transaction=original,
            amount='80.00',
            method=PaymentTransaction.Method.CASH,
            physical_receipt_number='REFUND-2',
            idempotency_key=uuid.uuid4(),
        )
        with self.assertRaises(ValidationError):
            record_refund(
                original_transaction=original,
                amount='30.00',
                method=PaymentTransaction.Method.CASH,
                idempotency_key=uuid.uuid4(),
            )
