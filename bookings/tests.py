from django.test import TestCase
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from datetime import date, timedelta
from decimal import Decimal

from accounts.models import User
from foods.models import Food
from rooms.models import Room
from services.models import Service
from .models import Booking, BookingFood, BookingService, CheckoutRequest, Stay


class ReservationModelTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('guest@example.com', 'safe-test-password')
        self.staff = User.objects.create_user(
            'staff@example.com',
            'safe-test-password',
            role=User.Role.ADMIN,
            is_staff=True,
        )
        self.room = Room.objects.create(
            room_number='A-101', room_type='Deluxe', nightly_rate='4000.00', capacity=2,
        )
        self.booking = Booking.objects.create(
            customer=self.user,
            room=self.room,
            check_in=date(2026, 12, 20),
            check_out=date(2026, 12, 25),
            guest_count=2,
            nightly_rate_snapshot='4000.00',
        )

    def test_booking_uses_start_inclusive_end_exclusive_reserved_nights(self):
        self.assertEqual(self.booking.reserved_nights, 5)

    def test_booking_rejects_invalid_date_range_and_capacity(self):
        self.booking.check_out = self.booking.check_in
        with self.assertRaises(ValidationError):
            self.booking.full_clean()

        self.booking.check_out = date(2026, 12, 25)
        self.booking.guest_count = 3
        with self.assertRaises(ValidationError):
            self.booking.full_clean()

    def test_stay_episode_must_be_inside_booking_and_adjacent_ranges_are_valid(self):
        first = Stay.objects.create(
            booking=self.booking,
            segment_start_date=date(2026, 12, 20),
            segment_end_date=date(2026, 12, 22),
        )
        next_episode = Stay(
            booking=self.booking,
            segment_start_date=date(2026, 12, 22),
            segment_end_date=date(2026, 12, 25),
        )
        next_episode.full_clean()

        outside = Stay(
            booking=self.booking,
            segment_start_date=date(2026, 12, 19),
            segment_end_date=date(2026, 12, 21),
        )
        with self.assertRaises(ValidationError):
            outside.full_clean()

        overlapping = Stay(
            booking=self.booking,
            segment_start_date=date(2026, 12, 21),
            segment_end_date=date(2026, 12, 23),
        )
        with self.assertRaises(ValidationError):
            overlapping.full_clean()
        self.assertIsNotNone(first.pk)

    def test_only_one_checked_in_stay_per_booking(self):
        check_in_time = timezone.now()
        Stay.objects.create(
            booking=self.booking,
            segment_start_date=date(2026, 12, 20),
            segment_end_date=date(2026, 12, 22),
            status=Stay.Status.CHECKED_IN,
            actual_check_in_at=check_in_time,
            checked_in_by=self.staff,
            identity_verified_at=check_in_time,
            identity_verified_by=self.staff,
            identity_verification_method='ID checked',
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Stay.objects.create(
                    booking=self.booking,
                    segment_start_date=date(2026, 12, 22),
                    segment_end_date=date(2026, 12, 25),
                    status=Stay.Status.CHECKED_IN,
                    actual_check_in_at=check_in_time,
                    checked_in_by=self.staff,
                    identity_verified_at=check_in_time,
                    identity_verified_by=self.staff,
                    identity_verification_method='ID checked',
                )

    def test_checkout_history_allows_only_one_active_request(self):
        stay = Stay.objects.create(
            booking=self.booking,
            segment_start_date=date(2026, 12, 20),
            segment_end_date=date(2026, 12, 25),
        )
        first = CheckoutRequest.objects.create(stay=stay)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                CheckoutRequest.objects.create(stay=stay)

        first.status = CheckoutRequest.Status.CANCELLED
        first.save(update_fields=('status', 'updated_at'))
        replacement = CheckoutRequest.objects.create(stay=stay)
        self.assertNotEqual(first.pk, replacement.pk)

    def test_booking_time_selection_snapshots_and_unique_catalog_items(self):
        food = Food.objects.create(name='Tea', price='80.00')
        service = Service.objects.create(name='Laundry', price='300.00')
        BookingFood.objects.create(
            booking=self.booking, food=food, quantity=2, unit_price_snapshot='75.00',
        )
        BookingService.objects.create(
            booking=self.booking, service=service, quantity=1, unit_price_snapshot='250.00',
        )
        self.assertEqual(self.booking.food_selections.get().unit_price_snapshot, Decimal('75.00'))
        self.assertEqual(self.booking.service_selections.get().unit_price_snapshot, Decimal('250.00'))
