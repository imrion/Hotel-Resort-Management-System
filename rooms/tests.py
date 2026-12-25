from django.test import Client, TestCase
from django.db import IntegrityError, transaction
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from accounts.models import User
from bookings.models import Booking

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


class AdminRoomListTests(TestCase):
    def setUp(self):
        self.url = reverse('admin_room_list')
        self.superuser = User.objects.create_superuser('rooms-list-admin@example.com', 'Admin-pass-92!')
        self.customer = User.objects.create_user('rooms-list-customer@example.com', 'Customer-pass-92!')

    def create_room(self, room_number, status, **kwargs):
        return Room.objects.create(
            room_number=room_number,
            room_type=kwargs.pop('room_type', 'Garden Suite'),
            nightly_rate=kwargs.pop('nightly_rate', '3200.00'),
            capacity=kwargs.pop('capacity', 2),
            included_meals=kwargs.pop('included_meals', 'Breakfast'),
            operational_status=status,
            **kwargs,
        )

    def test_superuser_can_open_database_backed_room_list(self):
        room = self.create_room('A-101', Room.OperationalStatus.ACTIVE)
        self.create_room('B-202', Room.OperationalStatus.INACTIVE, room_type='Ocean Suite')
        self.client.force_login(self.superuser)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'admin/admin-rooms.html')
        self.assertEqual(list(response.context['rooms']), list(Room.objects.all()))
        for value in (room.room_number, room.room_type, '3200', '2', 'Breakfast', 'Active', 'Inactive'):
            self.assertContains(response, value)
        self.assertNotContains(response, 'Delete room 101?')
        self.assertContains(response, 'aria-current="page">Rooms</a>')

    def test_anonymous_user_is_redirected_to_login(self):
        response = self.client.get(self.url)

        self.assertRedirects(response, f'{reverse("accounts:login")}?next={self.url}')

    @override_settings(DEBUG=False, ALLOWED_HOSTS=['testserver'])
    def test_non_superuser_receives_custom_403(self):
        self.client.force_login(self.customer)

        response = self.client.get(self.url)

        self.assertContains(response, 'You do not have access to this page', status_code=403)

    def test_database_search_matches_room_table_fields_and_preserves_query(self):
        self.create_room('A-101', Room.OperationalStatus.ACTIVE, room_type='Garden Suite')
        self.create_room('B-202', Room.OperationalStatus.MAINTENANCE, room_type='Ocean Suite')
        self.client.force_login(self.superuser)

        response = self.client.get(self.url, {'q': 'ocean'})

        self.assertEqual([room.room_number for room in response.context['rooms']], ['B-202'])
        self.assertContains(response, 'name="q"')
        self.assertContains(response, 'value="ocean"')
        self.assertNotContains(response, 'A-101')

    def test_each_model_status_filter_preserves_selection(self):
        for number, status in enumerate(Room.OperationalStatus.values, start=1):
            self.create_room(f'R-{number}', status)
        self.client.force_login(self.superuser)

        for status in Room.OperationalStatus.values:
            with self.subTest(status=status):
                response = self.client.get(self.url, {'status': status})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    [room.operational_status for room in response.context['rooms']],
                    [status],
                )
                self.assertContains(response, f'<option value="{status}" selected>')

    def test_empty_search_results_show_empty_state(self):
        self.create_room('A-101', Room.OperationalStatus.ACTIVE)
        self.client.force_login(self.superuser)

        response = self.client.get(self.url, {'q': 'no matching room'})

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context['rooms'])
        self.assertContains(response, 'No rooms found')
        self.assertContains(response, 'value="no matching room"')


class AdminRoomActionTests(TestCase):
    def setUp(self):
        self.superuser = User.objects.create_superuser('room-action-admin@example.com', 'Admin-pass-92!')
        self.customer = User.objects.create_user('room-action-customer@example.com', 'Customer-pass-92!')
        self.room = Room.objects.create(
            room_number='A-701',
            room_type='Ocean Suite',
            nightly_rate='6400.00',
            capacity=3,
        )
        self.delete_url = reverse('admin_room_delete')
        self.deactivate_url = reverse('admin_room_deactivate', args=[self.room.pk])
        self.list_url = reverse('admin_room_list')

    def create_booking(self):
        return Booking.objects.create(
            customer=self.customer,
            room=self.room,
            check_in='2027-04-10',
            check_out='2027-04-12',
            guest_count=2,
            nightly_rate_snapshot=self.room.nightly_rate,
        )

    def test_superuser_can_delete_unreferenced_room_with_post(self):
        self.client.force_login(self.superuser)

        response = self.client.post(self.delete_url, {'record_id': self.room.pk})

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers['Location'], self.list_url)
        self.assertFalse(Room.objects.filter(pk=self.room.pk).exists())
        self.assertContains(self.client.get(self.list_url), 'Room A-701 was permanently deleted.')

    def test_booking_history_blocks_permanent_delete_and_explains_deactivation(self):
        booking = self.create_booking()
        self.client.force_login(self.superuser)

        response = self.client.post(self.delete_url, {
            'record_id': self.room.pk,
            'q': 'A-701',
            'status': Room.OperationalStatus.ACTIVE,
        })

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers['Location'], f'{self.list_url}?q=A-701&status=ACTIVE')
        self.assertTrue(Room.objects.filter(pk=self.room.pk).exists())
        self.room.refresh_from_db()
        self.assertEqual(self.room.operational_status, Room.OperationalStatus.ACTIVE)
        self.assertEqual(booking.room_id, self.room.pk)
        filtered_response = self.client.get(response.headers['Location'])
        self.assertContains(filtered_response, 'has booking history and cannot be deleted')
        self.assertContains(filtered_response, 'Its booking records have been preserved.')
        self.assertContains(filtered_response, 'value="A-701"')
        self.assertContains(filtered_response, f'<option value="ACTIVE" selected>')

    def test_superuser_can_deactivate_room_with_booking_history(self):
        booking = self.create_booking()
        self.client.force_login(self.superuser)

        response = self.client.post(self.deactivate_url, {
            'q': 'A-701',
            'status': Room.OperationalStatus.ACTIVE,
        })

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers['Location'], f'{self.list_url}?q=A-701&status=ACTIVE')
        self.room.refresh_from_db()
        booking.refresh_from_db()
        self.assertEqual(self.room.operational_status, Room.OperationalStatus.INACTIVE)
        self.assertEqual(booking.room_id, self.room.pk)
        self.assertContains(self.client.get(self.list_url), 'Room A-701 was deactivated.')

    def test_anonymous_user_is_redirected_and_non_superuser_is_forbidden(self):
        for url in (self.delete_url, self.deactivate_url):
            with self.subTest(url=url, user='anonymous'):
                response = self.client.post(url, {'record_id': self.room.pk})
                self.assertRedirects(response, f'{reverse("accounts:login")}?next={url}')

        self.client.force_login(self.customer)
        for url in (self.delete_url, self.deactivate_url):
            with self.subTest(url=url, user='customer'):
                response = self.client.post(url, {'record_id': self.room.pk})
                self.assertEqual(response.status_code, 403)
        self.assertTrue(Room.objects.filter(pk=self.room.pk).exists())

    def test_get_request_cannot_delete_room(self):
        self.client.force_login(self.superuser)

        response = self.client.get(self.delete_url, {'record_id': self.room.pk})

        self.assertEqual(response.status_code, 405)
        self.assertTrue(Room.objects.filter(pk=self.room.pk).exists())

    def test_delete_rejects_invalid_and_missing_room_ids(self):
        self.client.force_login(self.superuser)

        for room_id in ('not-an-id', '0', '999999', '9' * 5000):
            with self.subTest(room_id=room_id):
                response = self.client.post(self.delete_url, {'record_id': room_id})
                self.assertEqual(response.status_code, 404)
        self.assertTrue(Room.objects.filter(pk=self.room.pk).exists())
        missing_deactivate_url = reverse('admin_room_deactivate', args=[999999])
        self.assertEqual(self.client.post(missing_deactivate_url).status_code, 404)

    def test_delete_form_uses_post_and_includes_csrf_token(self):
        self.client.force_login(self.superuser)

        response = self.client.get(self.list_url)

        self.assertContains(response, f'action="{self.delete_url}"')
        self.assertContains(response, 'id="del-modal"')
        self.assertContains(response, 'data-modal-open="del-modal"')
        self.assertContains(response, 'data-modal-close')
        self.assertContains(response, 'Confirm Delete')
        self.assertContains(response, 'Cancel')
        self.assertContains(response, 'method="post"')
        self.assertContains(response, 'name="csrfmiddlewaretoken"')
        self.assertContains(response, '/static/js/interactions.js')
        self.assertNotContains(response, 'Deactivate')

    def test_delete_rejects_post_without_csrf_token(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.superuser)

        response = csrf_client.post(self.delete_url, {'record_id': self.room.pk})

        self.assertEqual(response.status_code, 403)
        self.assertTrue(Room.objects.filter(pk=self.room.pk).exists())


class AdminRoomCreateTests(TestCase):
    def setUp(self):
        self.media_dir = self.enterContext(TemporaryDirectory())
        self.enterContext(override_settings(MEDIA_ROOT=self.media_dir))
        self.url = reverse('admin_room_form')
        self.list_url = reverse('admin_room_list')
        self.superuser = User.objects.create_superuser('room-create-admin@example.com', 'Admin-pass-92!')
        self.customer = User.objects.create_user('room-create-customer@example.com', 'Customer-pass-92!')

    @staticmethod
    def make_image(name='room.png'):
        buffer = BytesIO()
        Image.new('RGB', (2, 2), 'teal').save(buffer, format='PNG')
        return SimpleUploadedFile(name, buffer.getvalue(), content_type='image/png')

    def valid_data(self, **overrides):
        return {
            'room_number': 'A-501',
            'room_type': 'Ocean Deluxe',
            'nightly_rate': '7250.50',
            'capacity': '3',
            'operational_status': Room.OperationalStatus.ACTIVE,
            'included_meals': 'Breakfast',
            'description': 'Ocean-facing room',
            **overrides,
        }

    def test_superuser_get_renders_existing_add_room_template_and_csrf(self):
        self.client.force_login(self.superuser)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'admin/admin-room-form.html')
        self.assertContains(response, 'enctype="multipart/form-data"')
        self.assertContains(response, 'name="csrfmiddlewaretoken"')
        self.assertContains(response, 'rooms/room-image-preview.js')

    def test_anonymous_user_redirects_to_login(self):
        response = self.client.get(self.url)

        self.assertRedirects(response, f'{reverse("accounts:login")}?next={self.url}')

    @override_settings(DEBUG=False, ALLOWED_HOSTS=['testserver'])
    def test_non_superuser_receives_403(self):
        self.client.force_login(self.customer)

        response = self.client.get(self.url)

        self.assertContains(response, 'You do not have access to this page', status_code=403)

    def test_valid_post_creates_room_redirects_and_adds_success_message(self):
        self.client.force_login(self.superuser)

        response = self.client.post(self.url, self.valid_data())

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers['Location'], self.list_url)
        room = Room.objects.get(room_number='A-501')
        self.assertEqual(room.room_type, 'Ocean Deluxe')
        self.assertEqual(str(room.nightly_rate), '7250.50')
        self.assertEqual(room.capacity, 3)
        self.assertEqual(room.operational_status, Room.OperationalStatus.ACTIVE)
        self.assertEqual(room.included_meals, 'Breakfast')
        self.assertContains(self.client.get(self.list_url), 'Room was created successfully.')

    def test_invalid_required_numeric_and_unique_values_are_rejected(self):
        Room.objects.create(room_number='A-501', room_type='Existing', nightly_rate=1000, capacity=1)
        self.client.force_login(self.superuser)

        response = self.client.post(self.url, self.valid_data(
            room_number='A-501', nightly_rate='-1', capacity='0',
        ))

        self.assertEqual(response.status_code, 400)
        self.assertFalse(Room.objects.filter(room_type='Ocean Deluxe').exists())
        self.assertContains(response, 'room_number', status_code=400)
        self.assertContains(response, 'nightly_rate', status_code=400)
        self.assertContains(response, 'capacity', status_code=400)

    def test_uploaded_image_is_saved_and_associated_with_room(self):
        self.client.force_login(self.superuser)

        response = self.client.post(self.url, {**self.valid_data(), 'image': self.make_image()})

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers['Location'], self.list_url)
        room = Room.objects.get(room_number='A-501')
        self.assertTrue(room.image)
        self.assertTrue((Path(self.media_dir) / room.image.name).is_file())


class AdminRoomEditTests(TestCase):
    def setUp(self):
        self.media_dir = self.enterContext(TemporaryDirectory())
        self.enterContext(override_settings(MEDIA_ROOT=self.media_dir))
        self.superuser = User.objects.create_superuser('room-edit-admin@example.com', 'Admin-pass-92!')
        self.customer = User.objects.create_user('room-edit-customer@example.com', 'Customer-pass-92!')
        self.room = Room.objects.create(
            room_number='E-101',
            room_type='Garden Suite',
            nightly_rate='4200.00',
            capacity=2,
            operational_status=Room.OperationalStatus.ACTIVE,
            included_meals='Breakfast',
            description='Garden-facing room',
        )
        self.url = reverse('admin_room_edit', args=[self.room.pk])
        self.list_url = reverse('admin_room_list')

    @staticmethod
    def make_image(name, color):
        buffer = BytesIO()
        Image.new('RGB', (2, 2), color).save(buffer, format='PNG')
        return SimpleUploadedFile(name, buffer.getvalue(), content_type='image/png')

    def edit_data(self, **overrides):
        return {
            'room_number': 'E-101',
            'room_type': 'Ocean Suite',
            'nightly_rate': '5100.00',
            'capacity': '3',
            'operational_status': Room.OperationalStatus.MAINTENANCE,
            'included_meals': 'Breakfast and dinner',
            'description': 'Updated ocean-facing room',
            **overrides,
        }

    def test_superuser_can_open_edit_form_with_current_room_values(self):
        self.room.image = self.make_image('existing.png', 'green')
        self.room.save()
        self.client.force_login(self.superuser)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'admin/admin-room-form.html')
        self.assertContains(response, 'Edit room')
        self.assertContains(response, self.room.image.url)
        self.assertContains(response, 'value="Garden Suite"')

    def test_anonymous_user_is_redirected_to_login(self):
        response = self.client.get(self.url)

        self.assertRedirects(response, f'{reverse("accounts:login")}?next={self.url}')

    @override_settings(DEBUG=False, ALLOWED_HOSTS=['testserver'])
    def test_non_superuser_receives_403(self):
        self.client.force_login(self.customer)

        response = self.client.post(self.url, self.edit_data())

        self.assertEqual(response.status_code, 403)
        self.room.refresh_from_db()
        self.assertEqual(self.room.room_type, 'Garden Suite')

    def test_update_changes_room_and_preserves_existing_image_when_no_replacement_is_sent(self):
        self.room.image = self.make_image('existing.png', 'green')
        self.room.save()
        original_image = self.room.image.name
        self.client.force_login(self.superuser)

        response = self.client.post(self.url, self.edit_data())

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers['Location'], self.list_url)
        self.room.refresh_from_db()
        self.assertEqual(self.room.room_type, 'Ocean Suite')
        self.assertEqual(str(self.room.nightly_rate), '5100.00')
        self.assertEqual(self.room.capacity, 3)
        self.assertEqual(self.room.operational_status, Room.OperationalStatus.MAINTENANCE)
        self.assertEqual(self.room.image.name, original_image)
        self.assertContains(self.client.get(self.list_url), 'Room E-101 was updated successfully.')

    def test_uploaded_replacement_image_is_saved(self):
        self.room.image = self.make_image('existing.png', 'green')
        self.room.save()
        original_image = self.room.image.name
        self.client.force_login(self.superuser)

        response = self.client.post(
            self.url,
            {**self.edit_data(), 'image': self.make_image('replacement.png', 'blue')},
        )

        self.assertEqual(response.status_code, 302)
        self.room.refresh_from_db()
        self.assertNotEqual(self.room.image.name, original_image)
        self.assertTrue((Path(self.media_dir) / self.room.image.name).is_file())

    def test_invalid_update_does_not_change_room(self):
        self.client.force_login(self.superuser)

        response = self.client.post(self.url, self.edit_data(nightly_rate='-1', capacity='0'))

        self.assertEqual(response.status_code, 400)
        self.room.refresh_from_db()
        self.assertEqual(self.room.room_type, 'Garden Suite')
        self.assertEqual(str(self.room.nightly_rate), '4200.00')
        self.assertEqual(self.room.capacity, 2)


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


class RoomFilterTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('guest@example.com', password='test-password')
        self.rooms = [
            Room.objects.create(room_number=str(i), room_type=kind, capacity=capacity, nightly_rate=rate)
            for i, (kind, capacity, rate) in enumerate([
                ('Single', 1, 1000), ('Deluxe', 4, 4000), ('Single', 2, 2000),
            ], 1)
        ]
        Room.objects.create(room_number='closed', room_type='Closed', capacity=8, nightly_rate=10,
                            operational_status=Room.OperationalStatus.INACTIVE)
        self.url = reverse('room_filter')

    def ids(self, **params):
        response = self.client.get(self.url, params)
        self.assertEqual(response.status_code, 200)
        return [room['id'] for room in response.json()['rooms']]

    def test_type_capacity_and_sort(self):
        a, b, c = self.rooms
        self.assertEqual(self.ids(), [a.pk, b.pk, c.pk])
        self.assertEqual(self.ids(room_type='single'), [a.pk, c.pk])
        self.assertEqual(self.ids(guests=2), [b.pk, c.pk])
        self.assertEqual(self.ids(room_sort='price-low'), [a.pk, c.pk, b.pk])
        self.assertEqual(self.ids(room_sort='price-high'), [b.pk, c.pk, a.pk])
        self.assertEqual(self.ids(room_sort='capacity'), [b.pk, c.pk, a.pk])
        self.assertEqual(self.ids(room_type='single', guests=2, room_sort='price-high'), [c.pk])
        self.assertEqual(self.ids(room_type='single', guests=4), [])

    def test_confirmed_overlap_and_adjacent_dates(self):
        room = self.rooms[0]
        Booking.objects.create(customer=self.user, room=room, check_in='2027-01-10',
                               check_out='2027-01-12', guest_count=1, nightly_rate_snapshot=1000,
                               status=Booking.Status.CONFIRMED)
        Booking.objects.create(customer=self.user, room=self.rooms[1], check_in='2027-01-10',
                               check_out='2027-01-12', guest_count=1, nightly_rate_snapshot=4000,
                               status=Booking.Status.PENDING)
        self.assertEqual(self.ids(check_in='2027-01-11', check_out='2027-01-13'),
                         [self.rooms[1].pk, self.rooms[2].pk])
        self.assertIn(room.pk, self.ids(check_in='2027-01-12', check_out='2027-01-13'))
        self.assertIn(room.pk, self.ids(check_in='2027-01-09', check_out='2027-01-10'))
        self.assertEqual(self.ids(room_type='single', guests=2, check_in='2027-01-11',
                                  check_out='2027-01-13'), [self.rooms[2].pk])

    def test_invalid_inputs(self):
        for params in [
            {'check_in': 'bad'}, {'check_in': '2027-01-10'},
            {'check_in': '2027-01-12', 'check_out': '2027-01-10'},
            {'check_in': '2027-01-10', 'check_out': '2027-01-10'},
            {'guests': 0}, {'guests': 'abc'}, {'room_type': 'missing'},
            {'room_sort': 'unknown'}, {'page': 0}, {'page': 999},
        ]:
            with self.subTest(params=params):
                response = self.client.get(self.url, params)
                self.assertEqual(response.status_code, 400)
                self.assertIn('errors', response.json())

    def test_pagination_and_html(self):
        for i in range(4, 9):
            Room.objects.create(room_number=str(i), room_type='Single', capacity=2, nightly_rate=100)
        first = self.client.get(self.url).json()
        second = self.client.get(self.url, {'page': first['next_page']}).json()
        self.assertEqual(len(first['rooms']), 6)
        self.assertTrue(first['has_more'])
        self.assertEqual(len(second['rooms']), 2)
        self.assertFalse(second['has_more'])
        self.assertIn('data-room', first['rooms'][0]['html'])
        self.assertFalse(set(r['id'] for r in first['rooms']) & set(r['id'] for r in second['rooms']))

    def test_page_preserves_selection_and_empty_state(self):
        response = self.client.get(reverse('room_list'), {'room_type': 'single', 'room_sort': 'price-high'})
        self.assertContains(response, 'value="single" selected')
        self.assertContains(response, 'value="price-high" selected')
        self.assertContains(response, 'data-filter-url="' + self.url + '"')
        self.assertContains(self.client.get(reverse('room_list'), {'guests': 99}), 'No rooms match those filters')


class RoomDetailTests(TestCase):
    def setUp(self):
        self.first = Room.objects.create(
            room_number='D-101', room_type='Garden', description='Garden facing',
            capacity=2, nightly_rate=3200, included_meals='Breakfast',
            image='rooms/garden.png',
        )
        self.second = Room.objects.create(
            room_number='D-102', room_type='Ocean', description='Sea facing',
            capacity=4, nightly_rate=6000,
        )

    def test_cards_link_to_the_correct_room_and_details(self):
        listing = self.client.get(reverse('room_list'))
        for room in (self.first, self.second):
            with self.subTest(room=room.pk):
                url = reverse('room_detail') + f'?room={room.pk}'
                self.assertContains(listing, f'href="{url}"')
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context['room'].pk, room.pk)
                for value in (room.room_number, room.room_type, room.description, str(room.capacity)):
                    self.assertContains(response, value)
        self.assertContains(self.client.get(reverse('room_detail'), {'room': self.first.pk}), 'Breakfast')
        self.assertContains(self.client.get(reverse('room_detail'), {'room': self.first.pk}), '3200')

    def test_uploaded_image_and_fallbacks(self):
        url = reverse('room_detail')
        self.assertContains(self.client.get(url, {'room': self.first.pk}), self.first.image.url)
        self.assertContains(self.client.get(url, {'room': self.second.pk}), '/static/img/room-1.svg')
        self.second.image_url = 'https://example.com/ocean.png'
        self.second.save()
        self.assertContains(self.client.get(url, {'room': self.second.pk}), self.second.image_url)

    def test_unlisted_and_invalid_ids_return_404(self):
        url = reverse('room_detail')
        for status in (Room.OperationalStatus.INACTIVE, Room.OperationalStatus.MAINTENANCE):
            self.first.operational_status = status
            self.first.save()
            self.assertEqual(self.client.get(url, {'room': self.first.pk}).status_code, 404)
        for value in ('', 'abc', '-1', '0', '1.5', '１２', '9' * 5000, str(2**63)):
            with self.subTest(value=value[:20]):
                self.assertEqual(self.client.get(url, {'room': value}).status_code, 404)
        self.assertEqual(self.client.get(url).status_code, 404)
