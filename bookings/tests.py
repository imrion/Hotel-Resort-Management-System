from django.test import TestCase
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from datetime import date, timedelta
from decimal import Decimal

from accounts.models import User
from django.urls import reverse
from foods.models import Food
from rooms.models import Room
from services.models import Service
from payments.billing import calculate_booking_folio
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


class AdminBookingListTests(TestCase):
    def setUp(self):
        self.url = reverse('admin_booking_list')
        self.admin = User.objects.create_superuser('booking-admin@example.com', 'Admin-pass-92!')
        self.customer = User.objects.create_user(
            'rahim@example.com', 'Customer-pass-92!',
            first_name='Rahim', last_name='Uddin', phone='01700001042',
        )
        self.room = Room.objects.create(
            room_number='B-204', room_type='Deluxe Sea View', nightly_rate='9000.00', capacity=3,
        )
        self.booking = self.create_booking()

    def create_booking(self, *, status=Booking.Status.CONFIRMED):
        return Booking.objects.create(
            customer=self.customer,
            room=self.room,
            check_in=date(2027, 1, 10),
            check_out=date(2027, 1, 12),
            guest_count=2,
            nightly_rate_snapshot='4000.00',
            status=status,
        )

    def test_superuser_can_view_database_booking_list_and_sidebar_link(self):
        self.client.force_login(self.admin)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'admin/admin-bookings.html')
        self.assertEqual(list(response.context['bookings']), [self.booking])
        self.assertContains(response, f'#{self.booking.pk}')
        self.assertContains(response, 'Rahim Uddin')
        self.assertContains(response, '01700001042')
        self.assertContains(response, 'B-204 · Deluxe Sea View')
        self.assertContains(response, '10 Jan 2027')
        self.assertContains(response, '12 Jan 2027')
        self.assertContains(response, 'Confirmed')
        self.assertContains(response, 'No Stay')
        self.assertContains(response, 'BDT 8000')
        self.assertContains(response, f'href="{self.url}" aria-current="page">Bookings</a>')

    def test_anonymous_redirect_and_authenticated_non_superuser_denial(self):
        response = self.client.get(self.url)
        self.assertRedirects(response, f'{reverse("accounts:login")}?next={self.url}')

        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_booking_without_stay_is_rendered_as_no_stay(self):
        self.client.force_login(self.admin)

        response = self.client.get(self.url)

        self.assertContains(response, 'No Stay')
        self.assertEqual(list(response.context['bookings'][0].stays.all()), [])

    def test_multiple_stays_are_all_represented_without_selecting_one(self):
        first_stay = Stay.objects.create(
            booking=self.booking,
            segment_start_date=date(2027, 1, 10),
            segment_end_date=date(2027, 1, 11),
        )
        second_stay = Stay.objects.create(
            booking=self.booking,
            segment_start_date=date(2027, 1, 11),
            segment_end_date=date(2027, 1, 12),
            status=Stay.Status.CHECKED_IN,
            actual_check_in_at=timezone.now(),
            checked_in_by=self.admin,
            identity_verified_at=timezone.now(),
            identity_verified_by=self.admin,
            identity_verification_method='Government ID',
        )
        self.client.force_login(self.admin)

        response = self.client.get(self.url)

        self.assertContains(response, f'Stay #{first_stay.pk} · Not arrived')
        self.assertContains(response, f'Stay #{second_stay.pk} · Checked in')
        self.assertEqual(list(response.context['bookings'][0].stays.all()), [first_stay, second_stay])

    def test_search_matches_booking_id_guest_name_email_phone_and_room_fields(self):
        self.client.force_login(self.admin)

        for query in (
            str(self.booking.pk), 'Rahim Uddin', 'rahim@example.com',
            '01700001042', 'B-204', 'Deluxe Sea View',
        ):
            with self.subTest(query=query):
                response = self.client.get(self.url, {'q': query})
                self.assertEqual(list(response.context['bookings']), [self.booking])
                self.assertContains(response, 'value="{}"'.format(query))

    def test_search_with_out_of_range_numeric_identifier_returns_empty_state(self):
        self.client.force_login(self.admin)

        response = self.client.get(self.url, {'q': '9' * 100})

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context['bookings'])
        self.assertContains(response, 'No bookings found')

    def test_each_actual_booking_status_choice_can_filter(self):
        self.client.force_login(self.admin)
        for status, _label in Booking.Status.choices:
            with self.subTest(status=status):
                booking = self.create_booking(status=status)
                response = self.client.get(self.url, {'status': status})
                matching_bookings = list(response.context['bookings'])
                self.assertIn(booking, matching_bookings)
                self.assertTrue(all(item.status == status for item in matching_bookings))
                self.assertContains(response, f'<option value="{status}" selected>')

    def test_stay_status_filter_and_combined_filters(self):
        stay = Stay.objects.create(
            booking=self.booking,
            segment_start_date=date(2027, 1, 10),
            segment_end_date=date(2027, 1, 12),
        )
        self.client.force_login(self.admin)

        filtered = self.client.get(self.url, {'stay_status': Stay.Status.NOT_ARRIVED})
        self.assertEqual(list(filtered.context['bookings']), [self.booking])
        self.assertContains(filtered, f'Stay #{stay.pk} · Not arrived')

        combined = self.client.get(self.url, {
            'q': 'Rahim', 'status': Booking.Status.CONFIRMED,
            'stay_status': Stay.Status.NOT_ARRIVED,
        })
        self.assertEqual(list(combined.context['bookings']), [self.booking])
        self.assertContains(combined, 'value="Rahim"')
        self.assertContains(combined, f'<option value="{Booking.Status.CONFIRMED}" selected>')
        self.assertContains(combined, f'<option value="{Stay.Status.NOT_ARRIVED}" selected>')

    def test_empty_results_and_clear_filters_are_available(self):
        self.client.force_login(self.admin)

        response = self.client.get(self.url, {'q': 'no such booking'})

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context['bookings'])
        self.assertContains(response, 'No bookings found')
        self.assertContains(response, f'href="{self.url}">Clear filters</a>')

    def test_total_amount_uses_booking_snapshot_and_existing_folio_logic(self):
        self.room.nightly_rate = '9999.00'
        self.room.save(update_fields=('nightly_rate', 'updated_at'))
        food = Food.objects.create(name='Tea', price='100.00')
        BookingFood.objects.create(
            booking=self.booking, food=food, quantity=2, unit_price_snapshot='75.00',
        )
        expected = calculate_booking_folio(self.booking)['gross_total']
        self.client.force_login(self.admin)

        response = self.client.get(self.url)

        self.assertEqual(response.context['bookings'][0].total_amount, expected)
        self.assertEqual(expected, Decimal('8150.00'))
        self.assertContains(response, 'BDT 8150')
