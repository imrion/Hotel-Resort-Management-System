from django.test import TestCase
from django.urls import reverse

from rooms.models import Room
from services.models import Service


class HomeViewTests(TestCase):
    @staticmethod
    def make_room(room_number, **overrides):
        fields = {
            'room_type': 'Garden Suite',
            'capacity': 2,
            'nightly_rate': '3200.00',
            'included_meals': 'Breakfast included',
        }
        fields.update(overrides)
        return Room.objects.create(room_number=room_number, **fields)

    def test_homepage_renders_database_rooms_with_details_and_image_fallback(self):
        first = self.make_room('H-101', description='Garden-side suite')

        response = self.client.get(reverse('home'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Garden Suite')
        self.assertContains(response, 'Room H-101')
        self.assertContains(response, 'sleeps 2')
        self.assertContains(response, 'BDT 3200')
        self.assertContains(response, 'Breakfast included')
        self.assertContains(response, '/static/img/room-1.svg')
        self.assertContains(response, f'?room={first.pk}')
        self.assertEqual(list(response.context['rooms']), [first])

    def test_homepage_rooms_use_listing_eligibility_and_are_limited_to_three(self):
        rooms = [self.make_room(f'H-{number}') for number in range(101, 105)]
        self.make_room('H-999', operational_status=Room.OperationalStatus.INACTIVE)

        response = self.client.get(reverse('home'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['rooms']), rooms[:3])
        self.assertEqual(response.content.count(b'class="room-card"'), 3)
        self.assertNotContains(response, 'H-104')
        self.assertNotContains(response, 'H-999')

    def test_homepage_shows_empty_state_when_no_public_rooms_exist(self):
        self.make_room('H-999', operational_status=Room.OperationalStatus.MAINTENANCE)

        response = self.client.get(reverse('home'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'No rooms are available to show right now')
        self.assertNotContains(response, 'class="room-card"')

    def test_homepage_renders_available_services_from_database(self):
        Service.objects.create(
            name='Admin managed spa',
            category='Wellness',
            description='Current spa description',
            price='1800.00',
            is_available=True,
        )
        Service.objects.create(
            name='Unavailable shuttle',
            category='Transport',
            description='Should not be public',
            price='900.00',
            is_available=False,
        )

        response = self.client.get(reverse('home'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Admin managed spa')
        self.assertContains(response, 'Current spa description')
        self.assertContains(response, 'Wellness')
        self.assertContains(response, 'BDT 1800.00')
        self.assertNotContains(response, 'Unavailable shuttle')
        self.assertEqual(list(response.context['services']), list(Service.objects.filter(is_available=True)))

    def test_homepage_shows_empty_state_when_no_services_are_available(self):
        Service.objects.create(name='Unavailable item', price='100.00', is_available=False)

        response = self.client.get(reverse('home'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Guest services will appear here soon.')
        self.assertNotContains(response, 'Unavailable item')
