from django.test import TestCase
from django.db import IntegrityError, transaction
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from accounts.models import User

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


class RoomImageUploadTests(TestCase):
    def setUp(self):
        self.media_dir = self.enterContext(TemporaryDirectory())
        self.enterContext(override_settings(MEDIA_ROOT=self.media_dir))
        self.admin = User.objects.create_superuser('room-admin@example.com', 'test-password')
        self.client.force_login(self.admin)

    @staticmethod
    def make_image(name, color):
        buffer = BytesIO()
        Image.new('RGB', (2, 2), color).save(buffer, format='PNG')
        return SimpleUploadedFile(name, buffer.getvalue(), content_type='image/png')

    def test_admin_upload_and_replace_on_public_pages(self):
        data = {
            'room_number': 'A-101', 'room_type': 'Garden', 'nightly_rate': '3200',
            'capacity': 2, 'operational_status': Room.OperationalStatus.ACTIVE,
            'included_meals': '', 'description': 'Garden view',
            'image': self.make_image('first.png', 'green'),
        }
        response = self.client.post(reverse('admin:rooms_room_add'), data)
        self.assertEqual(response.status_code, 302)
        room = Room.objects.get(room_number='A-101')
        original = room.image.name
        self.assertTrue((Path(self.media_dir) / original).is_file())
        self.assertContains(self.client.get(reverse('room_list')), room.image.url)
        detail = reverse('room_detail') + f'?room={room.pk}'
        self.assertContains(self.client.get(detail), room.image.url)

        change = reverse('admin:rooms_room_change', args=[room.pk])
        self.assertContains(self.client.get(change), room.image.url)
        data['image'] = self.make_image('second.png', 'blue')
        self.assertEqual(self.client.post(change, data).status_code, 302)
        room.refresh_from_db()
        self.assertNotEqual(room.image.name, original)
        self.assertTrue((Path(self.media_dir) / original).is_file())
        self.assertTrue((Path(self.media_dir) / room.image.name).is_file())
        self.assertContains(self.client.get(reverse('room_list')), room.image.url)
        self.assertContains(self.client.get(detail), room.image.url)

    def test_legacy_url_remains_visible_without_upload(self):
        room = Room.objects.create(
            room_number='B-1', room_type='Standard', nightly_rate=1000, capacity=1,
            image_url='https://example.com/room.png',
        )
        self.assertContains(self.client.get(reverse('room_list')), room.image_url)
