from django.test import Client, TestCase, override_settings
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from datetime import date, timedelta
from decimal import Decimal
from urllib.parse import urlencode

from accounts.models import User
from django.urls import reverse
from foods.models import Food, FoodOrder, FoodOrderItem
from payments.models import PaymentTransaction
from rooms.models import Room
from services.models import Service, ServiceRequest
from payments.billing import calculate_booking_folio
from .models import Booking, BookingFood, BookingService, CheckoutRequest, Stay


class GuestDashboardAccessTests(TestCase):
    def setUp(self):
        self.customer = User.objects.create_user('dashboard-customer@example.com', 'safe-test-password')
        self.other_customer = User.objects.create_user('dashboard-other@example.com', 'safe-test-password')
        self.admin = User.objects.create_superuser('dashboard-admin@example.com', 'safe-test-password')
        self.room = Room.objects.create(
            room_number='DASH-101', room_type='Sea View', nightly_rate='4200.00', capacity=2,
        )
        self.url = reverse('guest_dashboard')

    def make_stay(self, customer, *, booking_status=Booking.Status.CONFIRMED, stay_status=Stay.Status.CHECKED_IN):
        booking = Booking.objects.create(
            customer=customer, room=self.room, check_in=date(2027, 3, 10),
            check_out=date(2027, 3, 12), guest_count=1, nightly_rate_snapshot='4200.00',
            status=booking_status,
        )
        values = {}
        if stay_status == Stay.Status.CHECKED_IN:
            now = timezone.now()
            values = {
                'actual_check_in_at': now, 'checked_in_by': self.admin,
                'identity_verified_at': now, 'identity_verified_by': self.admin,
                'identity_verification_method': 'Government ID',
            }
        return Stay.objects.create(
            booking=booking, segment_start_date=booking.check_in,
            segment_end_date=booking.check_out, status=stay_status, **values,
        )

    def test_anonymous_request_keeps_dashboard_as_login_next(self):
        response = self.client.get(self.url)
        self.assertRedirects(response, f'{reverse("accounts:login")}?next={self.url}')

    def test_only_owned_checked_in_stay_for_confirmed_booking_allows_dashboard(self):
        eligible = self.make_stay(self.customer)
        self.make_stay(self.customer, booking_status=Booking.Status.PENDING)
        self.make_stay(self.customer, stay_status=Stay.Status.NOT_ARRIVED)
        self.make_stay(self.other_customer)
        self.client.force_login(self.customer)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['active_stay'], eligible)
        self.assertEqual(response.context['active_stays'], [eligible])
        self.assertIn('gross_total', response.context['booking_folio'])
        self.assertIn('net_paid_total', response.context['booking_folio'])
        self.assertIn('balance_due', response.context['booking_folio'])
        self.assertContains(response, 'Booking Total')
        self.assertContains(response, 'Gross Total: BDT 8400.00')
        self.assertContains(response, 'Net paid: BDT 0.00')
        self.assertContains(response, 'Balance due: BDT 8400.00')
        self.assertContains(response, self.customer.email)
        self.assertContains(response, 'DASH-101')

    def test_confirmed_booking_without_checked_in_stay_is_denied(self):
        self.make_stay(self.customer, stay_status=Stay.Status.NOT_ARRIVED)
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_dashboard_food_cta_uses_public_menu_and_hides_unavailable_services_cta(self):
        self.make_stay(self.customer)
        self.client.force_login(self.customer)

        response = self.client.get(self.url)

        self.assertContains(response, f'href="{reverse("food_menu")}"')
        self.assertContains(response, 'Browse menu')
        self.assertNotContains(response, 'guest_food_order')
        self.assertNotContains(response, 'guest_services')
        self.assertNotContains(response, 'Resort Services')

    def test_non_customer_is_denied(self):
        stay = self.make_stay(self.admin)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        response = self.client.post(reverse('guest_checkout_request', kwargs={'stay_id': stay.pk}))
        self.assertEqual(response.status_code, 403)

    def test_requested_active_stay_is_selected_from_eligible_stays(self):
        first = self.make_stay(self.customer)
        second = self.make_stay(self.customer)
        self.client.force_login(self.customer)

        response = self.client.get(self.url, {'stay': second.pk})

        self.assertEqual(response.context['active_stay'], second)
        self.assertEqual(response.context['active_stays'], [first, second])

    def test_dashboard_activity_is_scoped_to_selected_stay(self):
        selected = self.make_stay(self.customer)
        other = self.make_stay(self.customer)
        service = Service.objects.create(name='Extra towels', price='0.00')
        selected_order = FoodOrder.objects.create(stay=selected, status=FoodOrder.Status.PREPARING)
        FoodOrder.objects.create(stay=other, status=FoodOrder.Status.DELIVERED)
        ServiceRequest.objects.create(
            stay=selected, service=service, quantity=1, unit_price_snapshot='0.00',
            status=ServiceRequest.Status.REQUESTED,
        )
        ServiceRequest.objects.create(
            stay=other, service=service, quantity=1, unit_price_snapshot='0.00',
            status=ServiceRequest.Status.REQUESTED,
        )
        CheckoutRequest.objects.create(stay=selected)
        CheckoutRequest.objects.create(stay=other)
        self.client.force_login(self.customer)

        response = self.client.get(self.url, {'stay': selected.pk})

        self.assertEqual(response.context['recent_order'], selected_order)
        self.assertEqual(response.context['pending_service_count'], 1)
        self.assertEqual(len(response.context['recent_activities']), 3)
        self.assertContains(response, 'Food order')
        self.assertContains(response, 'Extra towels')

    def test_dashboard_displays_checkout_inspection_update(self):
        stay = self.make_stay(self.customer)
        CheckoutRequest.objects.create(
            stay=stay, status=CheckoutRequest.Status.ROOM_INSPECTED,
            inspection_notes='Room inspection completed.',
        )
        self.client.force_login(self.customer)

        response = self.client.get(self.url, {'stay': stay.pk})

        self.assertContains(response, 'Room inspection completed.')

    def test_checkout_request_is_created_once_and_stay_remains_checked_in(self):
        stay = self.make_stay(self.customer)
        self.client.force_login(self.customer)
        url = reverse('guest_checkout_request', kwargs={'stay_id': stay.pk})

        first_response = self.client.post(url)
        second_response = self.client.post(url)

        self.assertRedirects(first_response, f'{self.url}?stay={stay.pk}')
        self.assertRedirects(second_response, f'{self.url}?stay={stay.pk}')
        self.assertEqual(CheckoutRequest.objects.filter(stay=stay).count(), 1)
        stay.refresh_from_db()
        self.assertEqual(stay.status, Stay.Status.CHECKED_IN)
        self.assertContains(self.client.get(self.url, {'stay': stay.pk}), 'Check-out request: Requested')

    def test_checkout_request_rejects_a_stay_owned_by_another_customer(self):
        stay = self.make_stay(self.other_customer)
        self.client.force_login(self.customer)

        response = self.client.post(reverse('guest_checkout_request', kwargs={'stay_id': stay.pk}))

        self.assertEqual(response.status_code, 403)
        self.assertFalse(CheckoutRequest.objects.filter(stay=stay).exists())

    def test_existing_later_checkout_status_is_preserved(self):
        stay = self.make_stay(self.customer)
        existing = CheckoutRequest.objects.create(stay=stay, status=CheckoutRequest.Status.BILL_REVIEWED)
        self.client.force_login(self.customer)

        response = self.client.post(reverse('guest_checkout_request', kwargs={'stay_id': stay.pk}))

        self.assertRedirects(response, f'{self.url}?stay={stay.pk}')
        self.assertEqual(CheckoutRequest.objects.filter(stay=stay).count(), 1)
        dashboard = self.client.get(self.url, {'stay': stay.pk})
        self.assertEqual(dashboard.context['active_checkout_request'], existing)
        self.assertContains(dashboard, 'Check-out request: Bill reviewed')


class CustomerBookingRequestTests(TestCase):
    def setUp(self):
        self.customer = User.objects.create_user('request-customer@example.com', 'safe-test-password')
        self.admin = User.objects.create_superuser('request-admin@example.com', 'safe-test-password')
        self.room = Room.objects.create(
            room_number='REQ-101',
            room_type='Sea View',
            nightly_rate='4200.00',
            capacity=3,
        )
        self.url = reverse('booking_create')
        self.data = {
            'room': self.room.pk,
            'check_in': '2027-03-10',
            'check_out': '2027-03-12',
            'guest_count': '2',
        }

    def test_anonymous_user_is_sent_to_login_and_customer_gets_prefilled_form(self):
        response = self.client.get(self.url, {
            'room': self.room.pk,
            'check_in': '2027-03-10',
            'check_out': '2027-03-12',
            'guests': '2',
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(f'{reverse("accounts:login")}?next='))

        self.client.force_login(self.customer)
        response = self.client.get(self.url, {
            'room': self.room.pk,
            'check_in': '2027-03-10',
            'check_out': '2027-03-12',
            'guests': '2',
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['form']['room'].value(), str(self.room.pk))
        self.assertEqual(response.context['form']['guest_count'].value(), '2')
        self.assertContains(response, 'BDT 4200')

    def test_customer_submission_creates_pending_booking_with_rate_snapshot_and_no_stay(self):
        self.client.force_login(self.customer)

        response = self.client.post(self.url, self.data)

        self.assertRedirects(response, reverse('home'))
        booking = Booking.objects.get()
        self.assertEqual(booking.customer, self.customer)
        self.assertEqual(booking.room, self.room)
        self.assertEqual(booking.status, Booking.Status.PENDING)
        self.assertEqual(booking.nightly_rate_snapshot, Decimal('4200.00'))
        self.assertEqual(booking.guest_count, 2)
        self.assertFalse(Stay.objects.filter(booking=booking).exists())
        self.assertFalse(hasattr(booking, 'total_amount'))

    @override_settings(DEBUG=False, ALLOWED_HOSTS=['testserver'])
    def test_non_customer_cannot_submit_booking_request(self):
        self.client.force_login(self.admin)

        response = self.client.post(self.url, self.data)

        self.assertEqual(response.status_code, 403)
        self.assertFalse(Booking.objects.exists())

    def test_booking_request_post_requires_csrf_token(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.customer)
        page = csrf_client.get(self.url)
        csrf_token = page.cookies['csrftoken'].value

        denied = csrf_client.post(self.url, self.data)
        self.assertEqual(denied.status_code, 403)
        self.assertFalse(Booking.objects.exists())

        response = csrf_client.post(self.url, self.data, HTTP_X_CSRFTOKEN=csrf_token)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Booking.objects.get().status, Booking.Status.PENDING)

    def test_invalid_dates_capacity_and_inactive_room_are_rejected(self):
        self.client.force_login(self.customer)

        bad_dates = {**self.data, 'check_out': '2027-03-10'}
        response = self.client.post(self.url, bad_dates)
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Booking.objects.exists())

        over_capacity = {**self.data, 'guest_count': '4'}
        response = self.client.post(self.url, over_capacity)
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Booking.objects.exists())

        self.room.operational_status = Room.OperationalStatus.INACTIVE
        self.room.save(update_fields=('operational_status',))
        response = self.client.post(self.url, self.data)
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Booking.objects.exists())

    def test_confirmed_overlap_is_rejected_but_adjacent_dates_are_allowed(self):
        Booking.objects.create(
            customer=self.customer,
            room=self.room,
            check_in=date(2027, 3, 8),
            check_out=date(2027, 3, 10),
            guest_count=1,
            nightly_rate_snapshot='4200.00',
            status=Booking.Status.CONFIRMED,
        )
        self.client.force_login(self.customer)

        response = self.client.post(self.url, self.data)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(Booking.objects.count(), 2)
        created = Booking.objects.exclude(status=Booking.Status.CONFIRMED).get()
        self.assertEqual(created.status, Booking.Status.PENDING)

        overlapping = {**self.data, 'check_in': '2027-03-09', 'check_out': '2027-03-11'}
        response = self.client.post(self.url, overlapping)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Booking.objects.count(), 2)

    def test_rooms_reserve_link_uses_booking_request_route_and_carries_search_values(self):
        self.client.force_login(self.customer)

        response = self.client.get(reverse('room_list'), {
            'check_in': '2027-03-10',
            'check_out': '2027-03-12',
            'guests': '2',
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            f'/bookings/request/?room={self.room.pk}&amp;check_in=2027-03-10&amp;check_out=2027-03-12&amp;guests=2',
        )


class CustomerBookingListTests(TestCase):
    def setUp(self):
        self.customer = User.objects.create_user('my-bookings@example.com', 'safe-test-password')
        self.other_customer = User.objects.create_user('other-bookings@example.com', 'safe-test-password')
        self.admin = User.objects.create_superuser('my-bookings-admin@example.com', 'safe-test-password')
        self.room = Room.objects.create(
            room_number='MINE-204',
            room_type='Deluxe Sea View',
            nightly_rate='4200.00',
            capacity=3,
        )
        self.booking = Booking.objects.create(
            customer=self.customer,
            room=self.room,
            check_in=date(2027, 4, 10),
            check_out=date(2027, 4, 12),
            guest_count=2,
            nightly_rate_snapshot='4200.00',
        )
        self.url = reverse('my_bookings')

    def test_customer_sees_only_own_database_bookings_and_snapshot_based_total(self):
        other_booking = Booking.objects.create(
            customer=self.other_customer,
            room=self.room,
            check_in=date(2027, 4, 15),
            check_out=date(2027, 4, 17),
            guest_count=1,
            nightly_rate_snapshot='9999.00',
        )
        self.client.force_login(self.customer)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual([booking.pk for booking in response.context['bookings']], [self.booking.pk])
        self.assertContains(response, f'#{self.booking.pk}')
        self.assertContains(response, 'BDT')
        self.assertContains(response, '8400')
        self.assertNotContains(response, f'#{other_booking.pk}')
        self.assertContains(response, 'No Stay yet')
        self.assertNotContains(response, 'Request cancellation')

    def test_anonymous_user_is_redirected_and_non_customer_is_denied(self):
        response = self.client.get(self.url)
        self.assertRedirects(response, f'{reverse("accounts:login")}?next={self.url}')

        self.client.force_login(self.admin)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_search_and_booking_status_filter_are_database_backed(self):
        confirmed = Booking.objects.create(
            customer=self.customer,
            room=self.room,
            check_in=date(2027, 5, 10),
            check_out=date(2027, 5, 12),
            guest_count=2,
            nightly_rate_snapshot='4200.00',
            status=Booking.Status.CONFIRMED,
        )
        self.client.force_login(self.customer)

        response = self.client.get(self.url, {'q': str(confirmed.pk), 'status': Booking.Status.CONFIRMED})

        self.assertEqual(response.status_code, 200)
        self.assertEqual([booking.pk for booking in response.context['bookings']], [confirmed.pk])
        self.assertEqual(response.context['filter_form']['status'].value(), Booking.Status.CONFIRMED)
        self.assertContains(response, 'Confirmed')
        self.assertContains(response, 'No Stay yet')

        response = self.client.get(self.url, {'q': 'not-a-booking'})
        self.assertEqual(response.context['bookings'].count(), 0)
        self.assertContains(response, 'No bookings found')

    def test_every_stay_segment_is_displayed_without_changing_booking_state(self):
        self.booking.status = Booking.Status.CONFIRMED
        self.booking.save(update_fields=('status', 'updated_at'))
        first_stay = Stay.objects.create(
            booking=self.booking,
            segment_start_date=date(2027, 4, 10),
            segment_end_date=date(2027, 4, 11),
        )
        second_stay = Stay.objects.create(
            booking=self.booking,
            segment_start_date=date(2027, 4, 11),
            segment_end_date=date(2027, 4, 12),
        )
        self.client.force_login(self.customer)

        response = self.client.get(self.url)

        self.assertContains(response, '10 Apr 2027')
        self.assertContains(response, '11 Apr 2027')
        self.assertContains(response, 'Not arrived')
        self.assertContains(response, '12 Apr 2027')
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.status, Booking.Status.CONFIRMED)

    def test_account_dropdown_links_to_my_bookings(self):
        self.client.force_login(self.customer)

        response = self.client.get(reverse('home'))

        self.assertContains(response, f'href="{self.url}">My Bookings</a>', html=False)
        self.assertNotContains(response, 'My Bookings (coming soon)')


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
        self.assertContains(
            response,
            f'href="{reverse("admin_booking_detail")}?booking={self.booking.pk}">Review</a>',
        )

    def test_pending_booking_row_has_working_csrf_protected_approve_and_reject_forms(self):
        pending = self.create_booking(status=Booking.Status.PENDING)
        self.client.force_login(self.admin)

        response = self.client.get(self.url)

        self.assertContains(response, f'action="{reverse("admin_booking_confirm", args=[pending.pk])}"')
        self.assertContains(response, f'action="{reverse("admin_booking_reject", args=[pending.pk])}"')
        self.assertContains(response, 'type="submit">Approve</button>')
        self.assertContains(response, 'type="submit">Reject</button>')
        self.assertContains(response, 'name="csrfmiddlewaretoken"')

    def test_confirmed_booking_without_stay_links_check_in_to_booking_detail(self):
        self.client.force_login(self.admin)

        response = self.client.get(self.url)

        self.assertContains(
            response,
            f'href="{reverse("admin_booking_detail")}?booking={self.booking.pk}">Check In</a>',
        )

    def test_list_check_in_and_check_out_links_select_the_matching_stay(self):
        not_arrived = Stay.objects.create(
            booking=self.booking,
            segment_start_date=date(2027, 1, 10),
            segment_end_date=date(2027, 1, 11),
        )
        checked_in = Stay.objects.create(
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

        detail_url = reverse('admin_booking_detail')
        self.assertContains(
            response,
            f'href="{detail_url}?booking={self.booking.pk}&amp;stay={not_arrived.pk}">Check In</a>',
        )
        self.assertContains(
            response,
            f'href="{detail_url}?booking={self.booking.pk}&amp;stay={checked_in.pk}">Check Out</a>',
        )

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

        self.assertContains(response, f'Stay #{first_stay.pk}')
        self.assertContains(response, 'Not arrived')
        self.assertContains(response, f'Stay #{second_stay.pk}')
        self.assertContains(response, 'Checked in')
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


class AdminBookingDetailTests(TestCase):
    def test_admin_can_start_checkout_without_guest_request(self):
        stay = self.make_checked_in_stay()
        url = reverse('admin_start_checkout', args=[self.booking.pk, stay.pk])
        self.client.force_login(self.customer)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url).status_code, 302)
        self.assertEqual(stay.checkout_requests.get().status, CheckoutRequest.Status.REQUESTED)
        self.client.post(url)
        self.assertEqual(stay.checkout_requests.count(), 1)
        stay.refresh_from_db()
        self.assertEqual(stay.status, Stay.Status.CHECKED_IN)

    def test_final_bill_requires_admin_and_completed_stays(self):
        url = reverse('admin_final_bill', args=[self.booking.pk])
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(url).status_code, 404)
        stay = self.make_checked_in_stay()
        stay.actual_check_out_at = timezone.now() + timedelta(minutes=1)
        stay.checked_out_by = self.admin
        stay.status = Stay.Status.CHECKED_OUT
        stay.save()
        self.booking.status = Booking.Status.COMPLETED
        self.booking.save()
        response = self.client.get(url)
        self.assertContains(response, 'Final Bill')
        self.assertContains(response, 'BDT 8000.00')
        self.assertEqual(response.context['folio']['balance_due'], Decimal('8000.00'))

    def setUp(self):
        self.url = reverse('admin_booking_detail')
        self.list_url = reverse('admin_booking_list')
        self.admin = User.objects.create_superuser('detail-admin@example.com', 'Admin-pass-92!')
        self.customer = User.objects.create_user(
            'detail-guest@example.com', 'Customer-pass-92!',
            first_name='Nadia', last_name='Karim', phone='01700001051',
        )
        self.other_customer = User.objects.create_user('other-detail@example.com', 'Customer-pass-92!')
        self.room = Room.objects.create(
            room_number='D-204', room_type='Deluxe Sea View', nightly_rate='9999.00', capacity=3,
        )
        self.booking = Booking.objects.create(
            customer=self.customer,
            room=self.room,
            check_in=date(2027, 1, 10),
            check_out=date(2027, 1, 12),
            guest_count=2,
            nightly_rate_snapshot='4000.00',
            status=Booking.Status.CONFIRMED,
            financial_status=Booking.FinancialStatus.UNPAID,
        )

    def detail_url(self, booking=None, stay=None):
        params = {'booking': (booking or self.booking).pk}
        if stay:
            params['stay'] = stay.pk
        return f'{self.url}?{urlencode(params)}'

    def make_checked_in_stay(self, *, booking=None, start=None, end=None):
        now = timezone.now()
        return Stay.objects.create(
            booking=booking or self.booking,
            segment_start_date=start or date(2027, 1, 10),
            segment_end_date=end or date(2027, 1, 12),
            status=Stay.Status.CHECKED_IN,
            actual_check_in_at=now,
            checked_in_by=self.admin,
            identity_verified_at=now,
            identity_verified_by=self.admin,
            identity_verification_method='Government ID',
        )

    def test_superuser_sees_real_guest_booking_and_room_details(self):
        self.client.force_login(self.admin)

        response = self.client.get(self.detail_url())

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'admin/admin-booking-detail.html')
        self.assertContains(response, f'Booking #{self.booking.pk}')
        self.assertContains(response, 'Nadia Karim')
        self.assertContains(response, 'detail-guest@example.com')
        self.assertContains(response, '01700001051')
        self.assertContains(response, 'Deluxe Sea View (D-204)')
        self.assertContains(response, '10 Jan 2027 – 12 Jan 2027 (2 nights)')
        self.assertContains(response, 'BDT 4000')
        self.assertContains(response, 'Created')
        self.assertContains(response, 'Last updated')
        self.assertContains(
            response,
            f'href="{self.list_url}" aria-current="page">Bookings</a>',
        )

    def test_anonymous_redirect_non_superuser_denial_and_missing_booking_404(self):
        response = self.client.get(self.detail_url())
        self.assertRedirects(
            response,
            f'{reverse("accounts:login")}?next={self.detail_url()}',
        )

        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(self.detail_url()).status_code, 403)

        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.client.get(f'{self.url}?booking=999999').status_code, 404)
        self.assertEqual(self.client.get(f'{self.url}?booking=invalid').status_code, 404)

    def test_optional_stay_id_must_belong_to_requested_booking(self):
        other_booking = Booking.objects.create(
            customer=self.other_customer,
            room=self.room,
            check_in=date(2027, 2, 1),
            check_out=date(2027, 2, 3),
            guest_count=1,
            nightly_rate_snapshot='4000.00',
        )
        other_stay = Stay.objects.create(
            booking=other_booking,
            segment_start_date=other_booking.check_in,
            segment_end_date=other_booking.check_out,
        )
        self.client.force_login(self.admin)

        response = self.client.get(self.detail_url(stay=other_stay))

        self.assertEqual(response.status_code, 404)

    def test_no_stay_and_multiple_stays_are_rendered_accurately(self):
        self.client.force_login(self.admin)
        no_stay_response = self.client.get(self.detail_url())
        self.assertContains(no_stay_response, 'No Stay')

        first_stay = Stay.objects.create(
            booking=self.booking,
            segment_start_date=date(2027, 1, 10),
            segment_end_date=date(2027, 1, 11),
        )
        second_stay = self.make_checked_in_stay(
            start=date(2027, 1, 11), end=date(2027, 1, 12),
        )
        response = self.client.get(self.detail_url(stay=second_stay))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f'Stay #{first_stay.pk}')
        self.assertContains(response, 'Not arrived')
        self.assertContains(response, f'Stay #{second_stay.pk}')
        self.assertContains(response, 'Checked in')
        self.assertEqual(list(response.context['stays']), [first_stay, second_stay])
        self.assertContains(response, 'Government ID')
        self.assertContains(response, 'Checked in by')
        self.assertContains(response, self.admin.email)
        self.assertContains(response, 'Identity verified at')

    def test_pending_detail_approve_and_reject_buttons_submit_to_existing_routes(self):
        self.booking.status = Booking.Status.PENDING
        self.booking.save(update_fields=('status', 'updated_at'))
        self.client.force_login(self.admin)

        response = self.client.get(self.detail_url())

        self.assertContains(response, f'action="{reverse("admin_booking_confirm", args=[self.booking.pk])}"')
        self.assertContains(response, f'action="{reverse("admin_booking_reject", args=[self.booking.pk])}"')

    def test_check_in_form_is_scoped_to_each_not_arrived_stay(self):
        stay = Stay.objects.create(
            booking=self.booking,
            segment_start_date=self.booking.check_in,
            segment_end_date=self.booking.check_out,
        )
        self.client.force_login(self.admin)

        response = self.client.get(self.detail_url(stay=stay))

        self.assertContains(response, f'action="{reverse("admin_booking_check_in", args=[self.booking.pk])}"')
        self.assertContains(response, f'name="stay_id" value="{stay.pk}"')
        self.assertContains(response, 'name="identity_confirmed" required')
        self.assertContains(response, 'name="booking_confirmed" required')

    def test_confirmed_booking_without_stay_can_create_and_physically_check_in(self):
        self.client.force_login(self.admin)

        response = self.client.post(reverse('admin_booking_check_in', args=[self.booking.pk]), {
            'guest_name': 'Nadia Karim',
            'guest_phone': '01700001051',
            'identity_verification_method': 'Government ID',
            'identity_confirmed': 'on',
            'booking_confirmed': 'on',
        }, follow=True)

        self.booking.refresh_from_db()
        stay = self.booking.stays.get()
        self.assertEqual(stay.status, Stay.Status.CHECKED_IN)
        self.assertEqual(stay.segment_start_date, self.booking.check_in)
        self.assertEqual(stay.segment_end_date, self.booking.check_out)
        self.assertEqual(stay.checked_in_by, self.admin)
        self.assertEqual(stay.identity_verification_method, 'Government ID')
        self.assertContains(response, f'Guest checked into Stay #{stay.pk}.')

    def test_check_in_rejects_mismatched_guest_details_and_missing_confirmation(self):
        stay = Stay.objects.create(
            booking=self.booking,
            segment_start_date=self.booking.check_in,
            segment_end_date=self.booking.check_out,
        )
        self.client.force_login(self.admin)
        url = reverse('admin_booking_check_in', args=[self.booking.pk])
        base_data = {
            'stay_id': stay.pk,
            'guest_name': 'Nadia Karim',
            'guest_phone': '01700001051',
            'identity_verification_method': 'Government ID',
            'identity_confirmed': 'on',
            'booking_confirmed': 'on',
        }

        mismatch = self.client.post(url, {**base_data, 'guest_phone': '01700009999'}, follow=True)
        self.assertContains(mismatch, 'Guest name and phone must match the Booking customer before check-in.')
        missing_check = self.client.post(url, {**base_data, 'identity_confirmed': ''}, follow=True)
        self.assertContains(missing_check, 'Please complete the guest, identity, and Booking verification fields.')
        stay.refresh_from_db()
        self.assertEqual(stay.status, Stay.Status.NOT_ARRIVED)

    def test_check_in_requires_superuser_post_and_a_confirmed_booking(self):
        url = reverse('admin_booking_check_in', args=[self.booking.pk])
        post_data = {
            'guest_name': 'Nadia Karim',
            'guest_phone': '01700001051',
            'identity_verification_method': 'Government ID',
            'identity_confirmed': 'on',
            'booking_confirmed': 'on',
        }
        self.assertRedirects(self.client.post(url, post_data), f'{reverse("accounts:login")}?next={url}')
        self.client.force_login(self.customer)
        self.assertEqual(self.client.post(url, post_data).status_code, 403)
        self.client.force_login(self.admin)
        self.booking.status = Booking.Status.PENDING
        self.booking.save(update_fields=('status', 'updated_at'))
        response = self.client.post(url, post_data, follow=True)
        self.assertContains(response, 'Stay episodes require a confirmed Booking.')
        self.assertFalse(self.booking.stays.exists())

    def test_checkout_button_only_appears_after_existing_checkout_workflow_is_ready(self):
        stay = self.make_checked_in_stay()
        checkout = CheckoutRequest.objects.create(
            stay=stay,
            status=CheckoutRequest.Status.ROOM_INSPECTED,
            inspection_result=CheckoutRequest.InspectionResult.PASSED,
            inspected_by=self.admin,
            inspected_at=timezone.now(),
        )
        self.client.force_login(self.admin)

        response = self.client.get(self.detail_url(stay=stay))

        self.assertContains(
            response,
            f'action="{reverse("admin_booking_check_out", args=[self.booking.pk, stay.pk, checkout.pk])}"',
        )

    def test_checkout_detail_actions_follow_review_payment_inspection_and_completion_workflows(self):
        self.booking.nightly_rate_snapshot = Decimal('0.00')
        self.booking.save(update_fields=('nightly_rate_snapshot', 'updated_at'))
        stay = self.make_checked_in_stay()
        checkout = CheckoutRequest.objects.create(stay=stay)
        self.client.force_login(self.admin)
        args = [self.booking.pk, stay.pk, checkout.pk]

        response = self.client.get(self.detail_url(stay=stay))
        self.assertContains(response, f'action="{reverse("admin_checkout_review_bill", args=args)}"')
        self.client.post(reverse('admin_checkout_review_bill', args=args))
        checkout.refresh_from_db()
        self.assertEqual(checkout.status, CheckoutRequest.Status.BILL_REVIEWED)

        response = self.client.get(self.detail_url(stay=stay))
        self.assertContains(response, f'action="{reverse("admin_checkout_verify_payment", args=args)}"')
        self.client.post(reverse('admin_checkout_verify_payment', args=args))
        checkout.refresh_from_db()
        self.assertEqual(checkout.status, CheckoutRequest.Status.PAYMENT_VERIFIED)

        response = self.client.get(self.detail_url(stay=stay))
        self.assertContains(response, f'action="{reverse("admin_checkout_inspect_room", args=args)}"')
        self.client.post(reverse('admin_checkout_inspect_room', args=args), {'result': 'PASSED', 'notes': 'Ready'})
        checkout.refresh_from_db()
        self.assertEqual(checkout.status, CheckoutRequest.Status.ROOM_INSPECTED)

        response = self.client.get(self.detail_url(stay=stay))
        self.assertContains(response, f'action="{reverse("admin_booking_check_out", args=args)}"')
        self.client.post(reverse('admin_booking_check_out', args=args))
        stay.refresh_from_db()
        checkout.refresh_from_db()
        self.assertEqual(stay.status, Stay.Status.CHECKED_OUT)
        self.assertEqual(checkout.status, CheckoutRequest.Status.COMPLETED)

    def test_checkout_actions_are_post_only_and_superuser_protected(self):
        stay = self.make_checked_in_stay()
        checkout = CheckoutRequest.objects.create(stay=stay)
        args = [self.booking.pk, stay.pk, checkout.pk]
        review_url = reverse('admin_checkout_review_bill', args=args)

        self.assertRedirects(self.client.post(review_url), f'{reverse("accounts:login")}?next={review_url}')
        self.client.force_login(self.customer)
        self.assertEqual(self.client.post(review_url).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(review_url).status_code, 405)

    def test_checkout_completion_uses_existing_checkout_workflow(self):
        self.booking.nightly_rate_snapshot = Decimal('0.00')
        self.booking.save(update_fields=('nightly_rate_snapshot', 'updated_at'))
        stay = self.make_checked_in_stay()
        checkout = CheckoutRequest.objects.create(
            stay=stay,
            status=CheckoutRequest.Status.ROOM_INSPECTED,
            inspection_result=CheckoutRequest.InspectionResult.PASSED,
            inspected_by=self.admin,
            inspected_at=timezone.now(),
        )
        url = reverse('admin_booking_check_out', args=[self.booking.pk, stay.pk, checkout.pk])
        self.client.force_login(self.admin)

        response = self.client.post(url, follow=True)

        self.assertContains(response, f'Checkout completed for Stay #{stay.pk}.')
        stay.refresh_from_db()
        checkout.refresh_from_db()
        self.booking.refresh_from_db()
        self.assertEqual(stay.status, Stay.Status.CHECKED_OUT)
        self.assertEqual(checkout.status, CheckoutRequest.Status.COMPLETED)
        self.assertEqual(self.booking.status, Booking.Status.COMPLETED)

    def test_checkout_cannot_skip_checkout_workflow_and_get_is_not_allowed(self):
        stay = self.make_checked_in_stay()
        checkout = CheckoutRequest.objects.create(stay=stay)
        url = reverse('admin_booking_check_out', args=[self.booking.pk, stay.pk, checkout.pk])
        self.client.force_login(self.admin)

        response = self.client.get(url)
        self.assertEqual(response.status_code, 405)
        response = self.client.post(url, follow=True)
        self.assertContains(response, 'A passed room inspection is required before checkout completion.')
        stay.refresh_from_db()
        checkout.refresh_from_db()
        self.assertEqual(stay.status, Stay.Status.CHECKED_IN)
        self.assertEqual(checkout.status, CheckoutRequest.Status.REQUESTED)

    def test_booking_stay_and_financial_status_are_separate_and_page_is_read_only(self):
        stay = self.make_checked_in_stay()
        checkout = CheckoutRequest.objects.create(stay=stay)
        booking_status = self.booking.status
        financial_status = self.booking.financial_status
        stay_status = stay.status
        checkout_status = checkout.status
        self.client.force_login(self.admin)

        response = self.client.get(self.detail_url(stay=stay))

        self.assertContains(response, 'Confirmed')
        self.assertContains(response, 'Unpaid')
        self.assertContains(response, 'Checked in')
        self.booking.refresh_from_db()
        stay.refresh_from_db()
        checkout.refresh_from_db()
        self.assertEqual(self.booking.status, booking_status)
        self.assertEqual(self.booking.financial_status, financial_status)
        self.assertEqual(stay.status, stay_status)
        self.assertEqual(checkout.status, checkout_status)
        self.assertEqual(self.client.post(self.detail_url(), {}).status_code, 405)

    def test_folio_uses_existing_helper_and_displays_verified_payments_and_refunds(self):
        stay = self.make_checked_in_stay()
        food = Food.objects.create(name='Tea', price='100.00')
        service = Service.objects.create(name='Laundry', price='300.00')
        BookingFood.objects.create(
            booking=self.booking, food=food, quantity=2, unit_price_snapshot='75.00',
        )
        BookingService.objects.create(
            booking=self.booking, service=service, quantity=1, unit_price_snapshot='250.00',
        )
        delivered_order = FoodOrder.objects.create(
            stay=stay, status=FoodOrder.Status.DELIVERED, processed_by=self.admin,
            processed_at=timezone.now(),
        )
        FoodOrderItem.objects.create(
            order=delivered_order, food=food, quantity=1, unit_price_snapshot='100.00',
        )
        ServiceRequest.objects.create(
            stay=stay, service=service, quantity=2, unit_price_snapshot='50.00',
            status=ServiceRequest.Status.COMPLETED, processed_by=self.admin,
            processed_at=timezone.now(),
        )
        verified_at = timezone.now()
        paid = PaymentTransaction.objects.create(
            booking=self.booking,
            stay=stay,
            transaction_type=PaymentTransaction.TransactionType.ADVANCE,
            status=PaymentTransaction.Status.PAID,
            amount='500.00',
            method=PaymentTransaction.Method.CASH,
            verified_by=self.admin,
            verified_at=verified_at,
        )
        PaymentTransaction.objects.create(
            booking=self.booking,
            transaction_type=PaymentTransaction.TransactionType.ADVANCE,
            status=PaymentTransaction.Status.PENDING,
            amount='900.00',
            method=PaymentTransaction.Method.CARD,
        )
        PaymentTransaction.objects.create(
            booking=self.booking,
            transaction_type=PaymentTransaction.TransactionType.ADVANCE,
            status=PaymentTransaction.Status.FAILED,
            amount='200.00',
            method=PaymentTransaction.Method.CARD,
            verified_by=self.admin,
            verified_at=verified_at,
        )
        PaymentTransaction.objects.create(
            booking=self.booking,
            stay=stay,
            transaction_type=PaymentTransaction.TransactionType.REFUND,
            status=PaymentTransaction.Status.REFUNDED,
            amount='100.00',
            method=PaymentTransaction.Method.CASH,
            refund_of=paid,
            verified_by=self.admin,
            verified_at=verified_at,
        )
        expected_folio = calculate_booking_folio(self.booking)
        self.client.force_login(self.admin)

        response = self.client.get(self.detail_url())

        self.assertEqual(response.context['folio'], expected_folio)
        self.assertEqual(expected_folio['room_charge'], Decimal('8000.00'))
        self.assertEqual(expected_folio['gross_total'], Decimal('8600.00'))
        self.assertEqual(expected_folio['verified_payments'], Decimal('500.00'))
        self.assertEqual(expected_folio['verified_refunds'], Decimal('100.00'))
        self.assertEqual(expected_folio['net_paid_total'], Decimal('400.00'))
        self.assertEqual(expected_folio['balance_due'], Decimal('8200.00'))
        self.assertContains(response, 'BDT 8000')
        self.assertContains(response, 'BDT 250')
        self.assertContains(response, 'BDT 350')
        self.assertContains(response, 'BDT 8600')
        self.assertContains(response, 'BDT 500')
        self.assertContains(response, 'BDT 100')
        self.assertContains(response, 'BDT 400')
        self.assertContains(response, 'BDT 8200')
        self.assertContains(response, 'Pending verification')
        self.assertContains(response, 'Failed')
        self.assertContains(response, 'Refunded and verified')
        self.assertContains(response, 'Stay #{}'.format(stay.pk))
        self.assertContains(response, self.admin.email)

    def test_empty_payment_history_is_clear(self):
        self.client.force_login(self.admin)

        response = self.client.get(self.detail_url())

        self.assertContains(response, 'No payment transactions')


class AdminBookingConfirmationTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('confirm-admin@example.com', 'Admin-pass-92!')
        self.customer = User.objects.create_user('confirm-customer@example.com', 'Customer-pass-92!')
        self.room = Room.objects.create(
            room_number='C-101', room_type='Coastal Deluxe', nightly_rate='5000.00', capacity=2,
        )
        self.booking = self.create_booking()
        self.url = reverse('admin_booking_confirm', args=[self.booking.pk])
        self.detail_url = f'{reverse("admin_booking_detail")}?booking={self.booking.pk}'

    def create_booking(self, *, status=Booking.Status.PENDING, start=date(2027, 3, 10), end=date(2027, 3, 12), guests=2):
        return Booking.objects.create(
            customer=self.customer,
            room=self.room,
            check_in=start,
            check_out=end,
            guest_count=guests,
            nightly_rate_snapshot='4800.00',
            status=status,
        )

    def post_as_admin(self, *, follow=False):
        self.client.force_login(self.admin)
        return self.client.post(self.url, follow=follow)

    def assert_booking_still_pending(self):
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.status, Booking.Status.PENDING)

    def test_superuser_confirms_pending_booking_and_returns_to_detail(self):
        response = self.post_as_admin(follow=True)

        self.assertEqual(response.redirect_chain, [(self.detail_url, 302)])
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.status, Booking.Status.CONFIRMED)
        self.assertFalse(self.booking.stays.exists())
        self.assertContains(response, f'Booking #{self.booking.pk} was confirmed successfully.')

    def test_anonymous_and_non_superuser_are_denied(self):
        response = self.client.post(self.url)
        self.assertRedirects(response, f'{reverse("accounts:login")}?next={self.url}')

        self.client.force_login(self.customer)
        response = self.client.post(self.url)

        self.assertEqual(response.status_code, 403)
        self.assert_booking_still_pending()

    def test_get_request_cannot_confirm_booking(self):
        self.client.force_login(self.admin)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 405)
        self.assert_booking_still_pending()

    def test_confirmation_requires_pending_booking(self):
        self.booking.status = Booking.Status.CONFIRMED
        self.booking.save(update_fields=('status', 'updated_at'))
        response = self.post_as_admin(follow=True)

        self.assertEqual(response.redirect_chain, [(self.detail_url, 302)])
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.status, Booking.Status.CONFIRMED)
        self.assertContains(response, 'Only a pending Booking can be confirmed.')

    def test_inactive_room_blocks_confirmation_without_changing_status(self):
        self.room.operational_status = Room.OperationalStatus.INACTIVE
        self.room.save(update_fields=('operational_status', 'updated_at'))

        self.post_as_admin()

        self.assert_booking_still_pending()

    def test_guest_capacity_blocks_confirmation_without_changing_status(self):
        self.booking.guest_count = self.room.capacity + 1
        self.booking.save(update_fields=('guest_count', 'updated_at'))

        response = self.post_as_admin(follow=True)

        self.assert_booking_still_pending()
        self.assertContains(response, 'Guest count exceeds the room capacity.')

    def test_overlapping_confirmed_booking_blocks_confirmation(self):
        self.create_booking(
            status=Booking.Status.CONFIRMED,
            start=date(2027, 3, 11),
            end=date(2027, 3, 13),
            guests=1,
        )

        response = self.post_as_admin(follow=True)

        self.assert_booking_still_pending()
        self.assertContains(response, 'The room is already confirmed for an overlapping date range.')

    def test_adjacent_confirmed_booking_does_not_block_confirmation(self):
        self.create_booking(
            status=Booking.Status.CONFIRMED,
            start=date(2027, 3, 10),
            end=date(2027, 3, 12),
            guests=1,
        )
        self.booking.check_in = date(2027, 3, 12)
        self.booking.check_out = date(2027, 3, 14)
        self.booking.save(update_fields=('check_in', 'check_out', 'updated_at'))
        self.url = reverse('admin_booking_confirm', args=[self.booking.pk])
        self.detail_url = f'{reverse("admin_booking_detail")}?booking={self.booking.pk}'

        response = self.post_as_admin()

        self.assertRedirects(response, self.detail_url)
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.status, Booking.Status.CONFIRMED)

    def test_repeated_confirmation_reports_error_and_keeps_confirmed_status(self):
        self.post_as_admin()
        response = self.client.post(self.url, follow=True)

        self.assertEqual(response.redirect_chain, [(self.detail_url, 302)])
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.status, Booking.Status.CONFIRMED)
        self.assertContains(response, 'Only a pending Booking can be confirmed.')

    def test_confirm_post_requires_csrf(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.admin)

        response = csrf_client.post(self.url)

        self.assertEqual(response.status_code, 403)
        self.assert_booking_still_pending()

    def test_detail_page_approve_control_is_a_csrf_protected_post_form(self):
        self.client.force_login(self.admin)
        detail_response = self.client.get(self.detail_url)

        self.assertContains(
            detail_response,
            f'action="{reverse("admin_booking_confirm", args=[self.booking.pk])}"',
        )
        self.assertContains(detail_response, 'name="csrfmiddlewaretoken"')
        self.assertContains(detail_response, 'type="submit">Approve</button>')


class AdminBookingRejectionTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('reject-admin@example.com', 'Admin-pass-92!')
        self.customer = User.objects.create_user('reject-customer@example.com', 'Customer-pass-92!')
        self.room = Room.objects.create(
            room_number='R-101', room_type='Garden Room', nightly_rate='3200.00', capacity=2,
        )
        self.booking = Booking.objects.create(
            customer=self.customer,
            room=self.room,
            check_in=date(2027, 4, 10),
            check_out=date(2027, 4, 12),
            guest_count=2,
            nightly_rate_snapshot='3200.00',
        )
        self.url = reverse('admin_booking_reject', args=[self.booking.pk])
        self.detail_url = f'{reverse("admin_booking_detail")}?booking={self.booking.pk}'

    def test_superuser_rejects_pending_booking_and_returns_to_detail(self):
        self.client.force_login(self.admin)

        response = self.client.post(self.url, follow=True)

        self.assertEqual(response.redirect_chain, [(self.detail_url, 302)])
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.status, Booking.Status.REJECTED)
        self.assertFalse(self.booking.stays.exists())
        self.assertContains(response, f'Booking #{self.booking.pk} was rejected.')

    def test_anonymous_and_non_superuser_are_denied(self):
        response = self.client.post(self.url)
        self.assertRedirects(response, f'{reverse("accounts:login")}?next={self.url}')

        self.client.force_login(self.customer)
        self.assertEqual(self.client.post(self.url).status_code, 403)
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.status, Booking.Status.PENDING)

    def test_get_cannot_reject_booking(self):
        self.client.force_login(self.admin)

        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.status, Booking.Status.PENDING)

    def test_non_pending_booking_is_unchanged_and_reports_error(self):
        self.booking.status = Booking.Status.CONFIRMED
        self.booking.save(update_fields=('status', 'updated_at'))
        self.client.force_login(self.admin)

        response = self.client.post(self.url, follow=True)

        self.booking.refresh_from_db()
        self.assertEqual(self.booking.status, Booking.Status.CONFIRMED)
        self.assertContains(response, 'Only a pending Booking can be rejected.')

    def test_post_requires_csrf(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.admin)

        response = csrf_client.post(self.url)

        self.assertEqual(response.status_code, 403)
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.status, Booking.Status.PENDING)
