from django.test import TestCase
from django.db import IntegrityError, transaction

from .models import Room


class RoomModelTests(TestCase):
    def test_room_defaults_to_active_and_preserves_included_meals(self):
        room = Room.objects.create(
            room_number='A-101',
            room_type='Deluxe',
            nightly_rate='4000.00',
            capacity=2,
            included_meals='Breakfast',
        )

        self.assertEqual(room.operational_status, Room.OperationalStatus.ACTIVE)
        self.assertEqual(room.included_meals, 'Breakfast')

    def test_room_number_is_unique(self):
        Room.objects.create(room_number='A-101', room_type='Deluxe', nightly_rate='4000', capacity=2)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Room.objects.create(room_number='A-101', room_type='Standard', nightly_rate='2500', capacity=2)
