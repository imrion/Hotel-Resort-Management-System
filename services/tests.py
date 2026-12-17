from django.test import TestCase
from django.db import IntegrityError, transaction
from datetime import date

from accounts.models import User
from bookings.models import Booking, Stay
from rooms.models import Room
from .models import Service, ServiceRequest


class ServiceModelTests(TestCase):
    def test_service_defaults_to_available(self):
        service = Service.objects.create(name='Laundry', price='300.00')

        self.assertTrue(service.is_available)

    def test_service_price_cannot_be_negative(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Service.objects.create(name='Invalid service', price='-1.00')

    def test_request_ownership_flows_through_stay_booking_customer(self):
        guest = User.objects.create_user('guest@example.com', 'safe-test-password')
        room = Room.objects.create(room_number='S-101', nightly_rate='100.00', capacity=2)
        booking = Booking.objects.create(
            customer=guest, room=room, check_in=date(2026, 12, 20),
            check_out=date(2026, 12, 22), guest_count=1, nightly_rate_snapshot='100.00',
        )
        stay = Stay.objects.create(
            booking=booking, segment_start_date=booking.check_in, segment_end_date=booking.check_out,
        )
        service = Service.objects.create(name='Laundry', price='300.00')
        request = ServiceRequest.objects.create(
            stay=stay, service=service, quantity=2, unit_price_snapshot='275.00',
        )

        self.assertEqual(request.stay.booking.customer, guest)
        self.assertEqual(request.stay, booking.stays.get())

    def test_request_quantity_and_price_are_constrained(self):
        guest = User.objects.create_user('guest@example.com', 'safe-test-password')
        room = Room.objects.create(room_number='S-102', nightly_rate='100.00', capacity=2)
        booking = Booking.objects.create(
            customer=guest, room=room, check_in=date(2026, 12, 20),
            check_out=date(2026, 12, 22), guest_count=1, nightly_rate_snapshot='100.00',
        )
        stay = Stay.objects.create(
            booking=booking, segment_start_date=booking.check_in, segment_end_date=booking.check_out,
        )
        service = Service.objects.create(name='Invalid snapshot service', price='300.00')
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ServiceRequest.objects.create(
                    stay=stay, service=service, quantity=0, unit_price_snapshot='300.00',
                )
