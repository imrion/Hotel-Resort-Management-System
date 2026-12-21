from datetime import date
from decimal import Decimal
import uuid

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from accounts.models import User
from bookings.models import Booking, Stay
from payments.models import PaymentTransaction
from rooms.models import Room


class PaymentTransactionModelTests(TestCase):
    def setUp(self):
        self.guest = User.objects.create_user('guest@example.com', 'safe-test-password')
        self.room = Room.objects.create(room_number='P-101', nightly_rate='200.00', capacity=2)
        self.booking = Booking.objects.create(
            customer=self.guest, room=self.room,
            check_in=date(2026, 12, 20), check_out=date(2026, 12, 22),
            guest_count=1, nightly_rate_snapshot='200.00',
        )
        self.stay = Stay.objects.create(
            booking=self.booking,
            segment_start_date=self.booking.check_in,
            segment_end_date=self.booking.check_out,
        )

    def test_booking_required_stay_optional_and_same_booking_validated(self):
        transaction_without_stay = PaymentTransaction.objects.create(
            booking=self.booking,
            transaction_type=PaymentTransaction.TransactionType.ADVANCE,
            amount='100.00', method=PaymentTransaction.Method.CASH,
        )
        transaction_with_stay = PaymentTransaction.objects.create(
            booking=self.booking, stay=self.stay,
            transaction_type=PaymentTransaction.TransactionType.FINAL_BILL,
            amount='300.00', method=PaymentTransaction.Method.CARD,
        )

        self.assertIsNone(transaction_without_stay.stay)
        self.assertEqual(transaction_with_stay.stay.booking_id, transaction_with_stay.booking_id)

        other_guest = User.objects.create_user('other@example.com', 'safe-test-password')
        other_room = Room.objects.create(room_number='P-102', nightly_rate='200.00', capacity=2)
        other_booking = Booking.objects.create(
            customer=other_guest, room=other_room,
            check_in=date(2026, 12, 20), check_out=date(2026, 12, 22),
            guest_count=1, nightly_rate_snapshot='200.00',
        )
        invalid = PaymentTransaction(
            booking=other_booking, stay=self.stay,
            transaction_type=PaymentTransaction.TransactionType.ADVANCE,
            amount=Decimal('100.00'), method=PaymentTransaction.Method.CASH,
        )
        with self.assertRaises(ValidationError):
            invalid.full_clean()

    def test_duplicate_idempotency_key_is_rejected(self):
        key = uuid.uuid4()
        PaymentTransaction.objects.create(
            booking=self.booking,
            transaction_type=PaymentTransaction.TransactionType.ADVANCE,
            amount='100.00', method=PaymentTransaction.Method.CASH,
            idempotency_key=key,
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                PaymentTransaction.objects.create(
                    booking=self.booking,
                    transaction_type=PaymentTransaction.TransactionType.ADVANCE,
                    amount='100.00', method=PaymentTransaction.Method.CASH,
                    idempotency_key=key,
                )

    def test_refund_must_link_to_same_booking_payment(self):
        original = PaymentTransaction.objects.create(
            booking=self.booking,
            transaction_type=PaymentTransaction.TransactionType.FINAL_BILL,
            amount='400.00', method=PaymentTransaction.Method.CASH,
        )
        refund = PaymentTransaction(
            booking=self.booking,
            transaction_type=PaymentTransaction.TransactionType.REFUND,
            amount=Decimal('100.00'), method=PaymentTransaction.Method.CASH,
            refund_of=original,
        )
        refund.full_clean()
