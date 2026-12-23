from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import Room


class PublicRoomListingTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(
            email='room-admin@example.com', password='test-password',
        )
        self.client.force_login(self.admin)

    def test_admin_changes_are_reflected_in_listing_and_detail(self):
        data = {
            'room_number': 'A-101',
            'room_type': 'Garden',
            'nightly_rate': '3200.00',
            'capacity': 2,
            'operational_status': Room.OperationalStatus.ACTIVE,
            'included_meals': 'Breakfast',
            'description': 'Garden view',
            'image_url': '',
        }
        response = self.client.post(reverse('admin:rooms_room_add'), data)
        self.assertEqual(response.status_code, 302)
        room = Room.objects.get(room_number='A-101')
        detail_url = reverse('room_detail') + f'?room={room.pk}'
        self.assertContains(self.client.get(reverse('room_list')), 'Garden')
        self.assertContains(self.client.get(detail_url), 'Garden view')

        data.update(room_type='Courtyard', nightly_rate='4100.00')
        response = self.client.post(reverse('admin:rooms_room_change', args=[room.pk]), data)
        self.assertEqual(response.status_code, 302)
        self.assertContains(self.client.get(reverse('room_list')), 'Courtyard')
        self.assertContains(self.client.get(detail_url), '4100')

        data['operational_status'] = Room.OperationalStatus.MAINTENANCE
        self.client.post(reverse('admin:rooms_room_change', args=[room.pk]), data)
        self.assertNotContains(self.client.get(reverse('room_list')), 'Courtyard')
        self.assertEqual(self.client.get(detail_url).status_code, 404)

    def test_empty_listing_and_inactive_rooms(self):
        Room.objects.create(
            room_number='B-1', room_type='Closed', nightly_rate=1000,
            capacity=1, operational_status=Room.OperationalStatus.INACTIVE,
        )
        response = self.client.get(reverse('room_list'))
        self.assertContains(response, 'No rooms match those filters')
        self.assertNotContains(response, 'Closed')
