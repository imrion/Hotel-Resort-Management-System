from datetime import date

from django.contrib.auth.models import Permission
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from bookings.models import Booking, BookingFood, CheckoutRequest, Stay
from bookings.workflows import (
    complete_checkout,
    confirm_booking,
    create_checkout_request,
    create_stay_episode,
    guest_checked_in_stays,
    inspect_checkout_room,
    physically_check_in,
    review_checkout_bill,
    verify_checkout_payment,
)
from foods.models import Food, FoodOrder
from foods.workflows import submit_food_order
from payments.billing import calculate_booking_folio
from payments.models import PaymentTransaction
from payments.services import record_payment, verify_payment_transaction
from rooms.models import Room
from services.models import Service, ServiceRequest
from services.workflows import submit_service_request


class ApprovedWorkflowTests(TestCase):
    def setUp(self):
        self.guest = User.objects.create_user('guest@example.com', 'safe-test-password')
        self.staff = User.objects.create_user(
            'staff@example.com', 'safe-test-password', is_staff=True, role=User.Role.ADMIN,
        )
        self.room = Room.objects.create(room_number='W-101', nightly_rate='200.00', capacity=2)
        self.booking = Booking.objects.create(
            customer=self.guest,
            room=self.room,
            check_in=date(2026, 12, 20),
            check_out=date(2026, 12, 24),
            guest_count=1,
            nightly_rate_snapshot='200.00',
            status=Booking.Status.CONFIRMED,
        )
        self.first_stay = Stay.objects.create(
            booking=self.booking,
            segment_start_date=date(2026, 12, 20),
            segment_end_date=date(2026, 12, 22),
        )
        self.second_stay = Stay.objects.create(
            booking=self.booking,
            segment_start_date=date(2026, 12, 22),
            segment_end_date=date(2026, 12, 24),
        )

    def grant(self, app, codename):
        permission = Permission.objects.get(content_type__app_label=app, codename=codename)
        self.staff.user_permissions.add(permission)
        for attr in ('_perm_cache', '_user_perm_cache', '_group_perm_cache'):
            if hasattr(self.staff, attr):
                delattr(self.staff, attr)

    def check_in(self, stay):
        self.grant('bookings', 'check_in_stay')
        return physically_check_in(
            stay_id=stay.pk,
            staff_user=self.staff,
            identity_verification_method='Government ID',
        )

    def test_checkin_requires_staff_permission_and_grants_guest_portal_only_afterwards(self):
        with self.assertRaises(PermissionDenied):
            physically_check_in(
                stay_id=self.first_stay.pk,
                staff_user=self.guest,
                identity_verification_method='Government ID',
            )
        self.assertFalse(guest_checked_in_stays(self.guest).exists())

        self.check_in(self.first_stay)
        self.assertEqual(list(guest_checked_in_stays(self.guest)), [self.first_stay])
        self.first_stay.refresh_from_db()
        self.assertIsNotNone(self.first_stay.actual_check_in_at)

    def test_confirmation_rechecks_half_open_room_availability(self):
        self.grant('bookings', 'confirm_booking')
        adjacent = Booking.objects.create(
            customer=self.guest, room=self.room,
            check_in=date(2026, 12, 24), check_out=date(2026, 12, 25),
            guest_count=1, nightly_rate_snapshot='200.00', status=Booking.Status.PENDING,
        )
        confirm_booking(booking_id=adjacent.pk, staff_user=self.staff)
        self.assertEqual(adjacent.__class__.objects.get(pk=adjacent.pk).status, Booking.Status.CONFIRMED)

        overlapping = Booking.objects.create(
            customer=self.guest, room=self.room,
            check_in=date(2026, 12, 23), check_out=date(2026, 12, 26),
            guest_count=1, nightly_rate_snapshot='200.00', status=Booking.Status.PENDING,
        )
        with self.assertRaises(ValidationError):
            confirm_booking(booking_id=overlapping.pk, staff_user=self.staff)

    def test_stay_episode_service_enforces_booking_range_and_overlap(self):
        self.grant('bookings', 'confirm_booking')
        room = Room.objects.create(room_number='W-102', nightly_rate='200.00', capacity=2)
        booking = Booking.objects.create(
            customer=self.guest, room=room,
            check_in=date(2026, 12, 20), check_out=date(2026, 12, 24),
            guest_count=1, nightly_rate_snapshot='200.00', status=Booking.Status.CONFIRMED,
        )
        created = create_stay_episode(
            booking_id=booking.pk,
            segment_start_date=date(2026, 12, 20),
            segment_end_date=date(2026, 12, 21),
            staff_user=self.staff,
        )
        self.assertIsNotNone(created.pk)
        with self.assertRaises(ValidationError):
            create_stay_episode(
                booking_id=booking.pk,
                segment_start_date=date(2026, 12, 20),
                segment_end_date=date(2026, 12, 22),
                staff_user=self.staff,
            )

    def test_guest_requests_are_owned_by_stay_and_blocked_by_active_checkout(self):
        self.check_in(self.first_stay)
        food = Food.objects.create(name='Tea', price='8.00')
        service = Service.objects.create(name='Laundry', price='12.00')
        order = submit_food_order(
            stay_id=self.first_stay.pk,
            guest_user=self.guest,
            items={food.pk: 2},
        )
        request = submit_service_request(
            stay_id=self.first_stay.pk,
            guest_user=self.guest,
            service_id=service.pk,
        )
        self.assertEqual(order.stay.booking.customer, self.guest)
        self.assertEqual(request.stay.booking.customer, self.guest)

        create_checkout_request(stay_id=self.first_stay.pk, guest_user=self.guest)
        with self.assertRaises(ValidationError):
            submit_food_order(
                stay_id=self.first_stay.pk,
                guest_user=self.guest,
                items={food.pk: 1},
            )
        other_guest = User.objects.create_user('other@example.com', 'safe-test-password')
        with self.assertRaises(PermissionDenied):
            submit_service_request(
                stay_id=self.first_stay.pk,
                guest_user=other_guest,
                service_id=service.pk,
            )

    def test_bill_review_rejects_unresolved_requests(self):
        self.check_in(self.first_stay)
        food = Food.objects.create(name='Soup', price='10.00')
        order = FoodOrder.objects.create(stay=self.first_stay)
        from foods.models import FoodOrderItem
        FoodOrderItem.objects.create(order=order, food=food, quantity=1, unit_price_snapshot='10.00')
        checkout = create_checkout_request(stay_id=self.first_stay.pk, guest_user=self.guest)
        self.grant('bookings', 'review_checkout_bill')
        with self.assertRaises(ValidationError):
            review_checkout_bill(checkout_request_id=checkout.pk, staff_user=self.staff)

    def test_bill_review_allows_current_requested_checkout_without_pending_orders(self):
        self.check_in(self.first_stay)
        checkout = create_checkout_request(stay_id=self.first_stay.pk, guest_user=self.guest)
        self.grant('bookings', 'review_checkout_bill')
        review_checkout_bill(checkout_request_id=checkout.pk, staff_user=self.staff)
        checkout.refresh_from_db()
        self.assertEqual(checkout.status, CheckoutRequest.Status.BILL_REVIEWED)

    def test_folio_charges_full_booking_range_once_and_excludes_pending_requests_and_payments(self):
        food = Food.objects.create(name='Tea', price='80.00')
        BookingFood.objects.create(
            booking=self.booking, food=food, quantity=2, unit_price_snapshot='75.00',
        )
        order = FoodOrder.objects.create(stay=self.first_stay, status=FoodOrder.Status.PENDING)
        from foods.models import FoodOrderItem
        FoodOrderItem.objects.create(order=order, food=food, quantity=1, unit_price_snapshot='80.00')
        service = Service.objects.create(name='Spa', price='50.00')
        ServiceRequest.objects.create(
            stay=self.first_stay, service=service, quantity=1, unit_price_snapshot='50.00',
        )
        PaymentTransaction.objects.create(
            booking=self.booking,
            transaction_type=PaymentTransaction.TransactionType.ADVANCE,
            amount='100.00',
            method=PaymentTransaction.Method.CASH,
        )

        folio = calculate_booking_folio(self.booking)
        self.assertEqual(folio['room_charge'], 800)
        self.assertEqual(folio['booking_food'], 150)
        self.assertEqual(folio['stay_food'], 0)
        self.assertEqual(folio['stay_services'], 0)
        self.assertEqual(folio['verified_payments'], 0)
        self.assertEqual(folio['gross_total'], 950)

    def test_checkout_completion_excludes_current_request_and_completes_booking_only_after_all_stays(self):
        self.check_in(self.first_stay)
        payment = record_payment(
            booking=self.booking,
            stay=self.first_stay,
            amount='800.00',
            method=PaymentTransaction.Method.CASH,
            transaction_type=PaymentTransaction.TransactionType.FINAL_BILL,
            physical_receipt_number='CHECKOUT-TEST-1',
            idempotency_key='4bb69356-5c98-4469-aeee-130d2a34ff45',
        )
        self.grant('payments', 'verify_payment_transaction')
        verify_payment_transaction(transaction_id=payment.pk, staff_user=self.staff, accepted=True)
        checkout = create_checkout_request(stay_id=self.first_stay.pk, guest_user=self.guest)

        self.grant('bookings', 'review_checkout_bill')
        review_checkout_bill(checkout_request_id=checkout.pk, staff_user=self.staff)
        self.grant('bookings', 'verify_checkout_payment')
        verify_checkout_payment(checkout_request_id=checkout.pk, staff_user=self.staff)
        self.grant('bookings', 'inspect_checkout_room')
        inspect_checkout_room(checkout_request_id=checkout.pk, staff_user=self.staff, passed=True)
        self.grant('bookings', 'complete_checkout')
        complete_checkout(checkout_request_id=checkout.pk, staff_user=self.staff)

        self.booking.refresh_from_db()
        self.first_stay.refresh_from_db()
        checkout.refresh_from_db()
        self.assertEqual(checkout.status, CheckoutRequest.Status.COMPLETED)
        self.assertFalse(checkout.closes_booking)
        self.assertEqual(self.first_stay.status, Stay.Status.CHECKED_OUT)
        self.assertEqual(self.booking.status, Booking.Status.CONFIRMED)

        self.check_in(self.second_stay)
        second_checkout = create_checkout_request(stay_id=self.second_stay.pk, guest_user=self.guest)
        review_checkout_bill(checkout_request_id=second_checkout.pk, staff_user=self.staff)
        verify_checkout_payment(checkout_request_id=second_checkout.pk, staff_user=self.staff)
        inspect_checkout_room(checkout_request_id=second_checkout.pk, staff_user=self.staff, passed=True)
        complete_checkout(checkout_request_id=second_checkout.pk, staff_user=self.staff)
        self.booking.refresh_from_db()
        second_checkout.refresh_from_db()
        self.assertTrue(second_checkout.closes_booking)
        self.assertEqual(self.booking.status, Booking.Status.COMPLETED)
