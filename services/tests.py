from django.test import Client, TestCase
from django.test import override_settings
from django.utils import timezone
from django.db import IntegrityError, transaction
from django.urls import reverse
from datetime import date
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from accounts.models import User
from bookings.models import Booking, BookingService, CheckoutRequest, Stay
from rooms.models import Room
from .models import Service, ServiceRequest


class AdminServiceListTests(TestCase):
    def setUp(self):
        self.url = reverse('admin_service_list')
        self.superuser = User.objects.create_superuser('service-list-admin@example.com', 'Admin-pass-92!')
        self.customer = User.objects.create_user('service-list-customer@example.com', 'Customer-pass-92!')

    def create_service(self, name, category='', description='', is_available=True, price='300.00'):
        return Service.objects.create(
            name=name,
            category=category,
            description=description,
            price=price,
            is_available=is_available,
        )

    def test_superuser_sees_database_services_and_active_sidebar_link(self):
        service = self.create_service('Garden Spa', 'Wellness', 'A quiet coastal treatment')
        self.client.force_login(self.superuser)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'admin/admin-services.html')
        self.assertEqual(list(response.context['services']), [service])
        self.assertContains(response, 'Garden Spa')
        self.assertContains(response, '300')
        self.assertContains(response, f'href="{self.url}" aria-current="page">Services</a>')
        self.assertNotContains(response, 'Swimming pool access')
        self.assertContains(response, f'href="{reverse("admin_service_form")}">Add service</a>')
        self.assertContains(response, f'href="{reverse("admin_service_edit", args=[service.pk])}">Edit</a>')
        self.assertContains(response, 'data-modal-open="del-modal"')

    def test_anonymous_user_is_redirected_to_login(self):
        response = self.client.get(self.url)

        self.assertRedirects(response, f'{reverse("accounts:login")}?next={self.url}')

    def test_authenticated_non_superuser_receives_403(self):
        self.client.force_login(self.customer)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

    def test_search_matches_name_category_and_description(self):
        name_match = self.create_service('Coastal Transfer', 'Travel', 'Comfortable arrival')
        category_match = self.create_service('Car service', 'Coastal travel', 'Private transfer')
        description_match = self.create_service(
            'Welcome ride', 'Transport', 'A scenic connection for airport visitors',
        )
        self.create_service('Laundry', 'Convenience', 'Fresh linens')
        self.client.force_login(self.superuser)

        for query, expected in (
            ('Coastal Transfer', [name_match]),
            ('Coastal travel', [category_match]),
            ('scenic connection', [description_match]),
        ):
            with self.subTest(query=query):
                response = self.client.get(self.url, {'q': query})
                self.assertEqual(response.status_code, 200)
                self.assertCountEqual(response.context['services'], expected)
                self.assertContains(response, f'value="{query}"')

    def test_available_and_unavailable_filters(self):
        available = self.create_service('Open pool', is_available=True)
        unavailable = self.create_service('Closed pool', is_available=False)
        self.client.force_login(self.superuser)

        for value, expected in (
            ('available', [available]),
            ('unavailable', [unavailable]),
        ):
            with self.subTest(availability=value):
                response = self.client.get(self.url, {'availability': value})
                self.assertEqual(response.status_code, 200)
                self.assertCountEqual(response.context['services'], expected)
                self.assertContains(response, f'<option value="{value}" selected>')

    def test_combined_search_and_availability_filter(self):
        available = self.create_service('Spa session', 'Wellness', is_available=True)
        self.create_service('Spa session', 'Wellness', is_available=False)
        self.create_service('Laundry', 'Wellness', is_available=True)
        self.client.force_login(self.superuser)

        response = self.client.get(self.url, {'q': 'Spa', 'availability': 'available'})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['services']), [available])
        self.assertContains(response, 'value="Spa"')
        self.assertContains(response, '<option value="available" selected>')

    def test_empty_results_show_empty_state(self):
        self.create_service('Laundry', 'Convenience')
        self.client.force_login(self.superuser)

        response = self.client.get(self.url, {'q': 'No matching service'})

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context['services'].exists())
        self.assertContains(response, 'No services found')


class AdminServiceCreateTests(TestCase):
    def setUp(self):
        self.url = reverse('admin_service_form')
        self.list_url = reverse('admin_service_list')
        self.superuser = User.objects.create_superuser('service-add-admin@example.com', 'Admin-pass-92!')
        self.customer = User.objects.create_user('service-add-customer@example.com', 'Customer-pass-92!')

    def valid_data(self, **overrides):
        return {
            'name': 'Airport pickup',
            'category': 'Transport',
            'description': 'Pickup from the airport',
            'price': '1500.50',
            'is_available': 'on',
            **overrides,
        }

    def test_superuser_can_open_add_service_form(self):
        self.client.force_login(self.superuser)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'admin/admin-service-form.html')
        self.assertContains(response, 'name="name"')
        self.assertContains(response, 'name="category"')
        self.assertContains(response, 'name="description"')
        self.assertContains(response, 'name="price"')
        self.assertContains(response, 'name="is_available"')
        self.assertContains(response, 'name="image"')
        self.assertContains(response, 'enctype="multipart/form-data"')
        self.assertNotContains(response, 'name="unit"')

    def test_anonymous_user_is_redirected_and_non_superuser_is_denied(self):
        response = self.client.get(self.url)
        self.assertRedirects(response, f'{reverse("accounts:login")}?next={self.url}')

        self.client.force_login(self.customer)
        response = self.client.post(self.url, self.valid_data())

        self.assertEqual(response.status_code, 403)
        self.assertFalse(Service.objects.exists())

    def test_successful_creation_redirects_and_displays_success_message(self):
        self.client.force_login(self.superuser)

        response = self.client.post(self.url, self.valid_data())

        self.assertRedirects(response, self.list_url, fetch_redirect_response=False)
        service = Service.objects.get(name='Airport pickup')
        self.assertEqual(service.category, 'Transport')
        self.assertEqual(service.description, 'Pickup from the airport')
        self.assertEqual(str(service.price), '1500.50')
        self.assertTrue(service.is_available)
        list_response = self.client.get(self.list_url)
        self.assertContains(list_response, 'Service Airport pickup was created successfully.')

    def test_category_and_description_are_optional(self):
        self.client.force_login(self.superuser)

        response = self.client.post(self.url, self.valid_data(category='', description=''))

        self.assertEqual(response.status_code, 302)
        service = Service.objects.get(name='Airport pickup')
        self.assertEqual(service.category, '')
        self.assertEqual(service.description, '')
        self.assertFalse(service.image)

    def test_optional_image_upload_is_saved_under_services_media_folder(self):
        buffer = BytesIO()
        Image.new('RGB', (2, 2), 'teal').save(buffer, format='PNG')
        upload = SimpleUploadedFile('spa.png', buffer.getvalue(), content_type='image/png')
        self.client.force_login(self.superuser)

        with TemporaryDirectory() as media_dir, override_settings(MEDIA_ROOT=media_dir):
            response = self.client.post(self.url, {**self.valid_data(), 'image': upload})

            self.assertEqual(response.status_code, 302)
            service = Service.objects.get(name='Airport pickup')
            self.assertTrue(service.image.name.startswith('services/'))
            self.assertTrue((Path(media_dir) / service.image.name).is_file())

    def test_invalid_name_and_negative_price_preserve_submitted_values(self):
        self.client.force_login(self.superuser)

        for data, error_field, submitted_value in (
            (self.valid_data(name=''), 'name', '1500.50'),
            (self.valid_data(price='-10.00'), 'price', '-10.00'),
        ):
            with self.subTest(error_field=error_field):
                response = self.client.post(self.url, data)
                self.assertEqual(response.status_code, 400)
                self.assertIn(error_field, response.context['form'].errors)
                self.assertContains(response, f'name="{error_field}"', status_code=400)
                self.assertContains(response, f'value="{submitted_value}"', status_code=400)
        self.assertFalse(Service.objects.exists())

    def test_unavailable_checkbox_value_is_saved(self):
        self.client.force_login(self.superuser)

        response = self.client.post(self.url, self.valid_data(is_available=''))

        self.assertEqual(response.status_code, 302)
        service = Service.objects.get(name='Airport pickup')
        self.assertFalse(service.is_available)

    def test_post_without_csrf_token_is_rejected(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.superuser)

        response = csrf_client.post(self.url, self.valid_data())

        self.assertEqual(response.status_code, 403)
        self.assertFalse(Service.objects.exists())


class AdminServiceEditTests(TestCase):
    def setUp(self):
        self.media_dir = self.enterContext(TemporaryDirectory())
        self.enterContext(override_settings(MEDIA_ROOT=self.media_dir))
        self.list_url = reverse('admin_service_list')
        self.superuser = User.objects.create_superuser('service-edit-admin@example.com', 'Admin-pass-92!')
        self.customer = User.objects.create_user('service-edit-customer@example.com', 'Customer-pass-92!')
        self.service = Service.objects.create(
            name='Spa session',
            category='Wellness',
            description='Relaxing treatment',
            price='1800.00',
            is_available=True,
        )
        self.url = reverse('admin_service_edit', args=[self.service.pk])

    @staticmethod
    def make_image(name, color):
        buffer = BytesIO()
        Image.new('RGB', (2, 2), color).save(buffer, format='PNG')
        return SimpleUploadedFile(name, buffer.getvalue(), content_type='image/png')

    def edit_data(self, **overrides):
        return {
            'name': 'Updated spa session',
            'category': 'Wellness',
            'description': 'Updated treatment description',
            'price': '1950.50',
            'is_available': 'on',
            **overrides,
        }

    def test_superuser_get_prefills_existing_fields_and_image_preview(self):
        self.service.image = self.make_image('current.png', 'teal')
        self.service.save()
        self.client.force_login(self.superuser)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'admin/admin-service-form.html')
        self.assertContains(response, 'Edit service')
        self.assertContains(response, 'value="Spa session"')
        self.assertContains(response, 'value="Wellness"')
        self.assertContains(response, 'value="1800.00"')
        self.assertContains(response, 'Relaxing treatment')
        self.assertContains(response, f'src="{self.service.image.url}"')
        self.assertContains(response, 'name="csrfmiddlewaretoken"')

    def test_anonymous_redirect_and_non_superuser_denial(self):
        response = self.client.get(self.url)
        self.assertRedirects(response, f'{reverse("accounts:login")}?next={self.url}')

        self.client.force_login(self.customer)
        response = self.client.post(self.url, self.edit_data())

        self.assertEqual(response.status_code, 403)
        self.service.refresh_from_db()
        self.assertEqual(self.service.name, 'Spa session')

    def test_successful_update_changes_only_selected_service_and_shows_message(self):
        other_service = Service.objects.create(name='Laundry', price='200.00')
        self.client.force_login(self.superuser)

        response = self.client.post(self.url, self.edit_data())

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers['Location'], self.list_url)
        self.service.refresh_from_db()
        other_service.refresh_from_db()
        self.assertEqual(self.service.name, 'Updated spa session')
        self.assertEqual(self.service.category, 'Wellness')
        self.assertEqual(str(self.service.price), '1950.50')
        self.assertEqual(other_service.name, 'Laundry')
        self.assertContains(
            self.client.get(self.list_url),
            'Service Updated spa session was updated successfully.',
        )

    def test_optional_image_replacement_is_saved(self):
        self.service.image = self.make_image('current.png', 'teal')
        self.service.save()
        old_image_name = self.service.image.name
        self.client.force_login(self.superuser)

        response = self.client.post(
            self.url,
            {**self.edit_data(), 'image': self.make_image('replacement.png', 'gold')},
        )

        self.assertEqual(response.status_code, 302)
        self.service.refresh_from_db()
        self.assertNotEqual(self.service.image.name, old_image_name)
        self.assertTrue((Path(self.media_dir) / self.service.image.name).is_file())

    def test_existing_image_is_preserved_when_no_replacement_is_uploaded(self):
        self.service.image = self.make_image('current.png', 'teal')
        self.service.save()
        old_image_name = self.service.image.name
        self.client.force_login(self.superuser)

        response = self.client.post(self.url, self.edit_data())

        self.assertEqual(response.status_code, 302)
        self.service.refresh_from_db()
        self.assertEqual(self.service.image.name, old_image_name)

    def test_optional_fields_and_invalid_values_are_handled(self):
        self.client.force_login(self.superuser)

        optional_response = self.client.post(self.url, self.edit_data(category='', description=''))
        self.assertEqual(optional_response.status_code, 302)
        self.service.refresh_from_db()
        self.assertEqual(self.service.category, '')
        self.assertEqual(self.service.description, '')

        invalid_response = self.client.post(self.url, self.edit_data(name='', price='-1.00'))
        self.assertEqual(invalid_response.status_code, 400)
        self.assertIn('name', invalid_response.context['form'].errors)
        self.assertIn('price', invalid_response.context['form'].errors)
        self.assertContains(invalid_response, 'value="-1.00"', status_code=400)
        self.service.refresh_from_db()
        self.assertEqual(self.service.name, 'Updated spa session')
        self.assertEqual(str(self.service.price), '1950.50')

    def test_post_without_csrf_token_is_rejected(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.superuser)

        response = csrf_client.post(self.url, self.edit_data())

        self.assertEqual(response.status_code, 403)
        self.service.refresh_from_db()
        self.assertEqual(self.service.name, 'Spa session')

    def test_list_edit_links_point_to_each_service_id(self):
        second_service = Service.objects.create(name='Laundry', price='200.00')
        self.client.force_login(self.superuser)

        response = self.client.get(self.list_url)

        self.assertContains(response, f'href="{reverse("admin_service_edit", args=[self.service.pk])}">Edit</a>')
        self.assertContains(response, f'href="{reverse("admin_service_edit", args=[second_service.pk])}">Edit</a>')

    def test_nonexistent_service_id_returns_404(self):
        self.client.force_login(self.superuser)
        missing_url = reverse('admin_service_edit', args=[999999])

        self.assertEqual(self.client.get(missing_url).status_code, 404)
        self.assertEqual(self.client.post(missing_url, self.edit_data()).status_code, 404)


class AdminServiceDeleteTests(TestCase):
    def setUp(self):
        self.list_url = reverse('admin_service_list')
        self.delete_url = reverse('admin_service_delete')
        self.superuser = User.objects.create_superuser('service-delete-admin@example.com', 'Admin-pass-92!')
        self.customer = User.objects.create_user('service-delete-customer@example.com', 'Customer-pass-92!')
        self.service = Service.objects.create(name='Airport pickup', price='1500.00')

    def delete_data(self, **overrides):
        return {'record_id': str(self.service.pk), **overrides}

    def create_booking(self):
        room = Room.objects.create(room_number='SD-101', nightly_rate='100.00', capacity=2)
        return Booking.objects.create(
            customer=self.customer,
            room=room,
            check_in=date(2026, 12, 20),
            check_out=date(2026, 12, 22),
            guest_count=1,
            nightly_rate_snapshot='100.00',
        )

    def test_superuser_deletes_unreferenced_service_and_preserves_list_filters(self):
        self.client.force_login(self.superuser)

        response = self.client.post(
            self.delete_url,
            self.delete_data(q='airport', availability='available'),
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers['Location'], f'{self.list_url}?q=airport&availability=available')
        self.assertFalse(Service.objects.filter(pk=self.service.pk).exists())
        list_response = self.client.get(response.headers['Location'])
        self.assertContains(list_response, 'Service Airport pickup was permanently deleted.')

    def test_service_request_history_blocks_permanent_deletion(self):
        booking = self.create_booking()
        stay = Stay.objects.create(
            booking=booking,
            segment_start_date=booking.check_in,
            segment_end_date=booking.check_out,
        )
        ServiceRequest.objects.create(
            stay=stay,
            service=self.service,
            quantity=1,
            unit_price_snapshot=self.service.price,
        )
        self.client.force_login(self.superuser)

        response = self.client.post(self.delete_url, self.delete_data())

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers['Location'], self.list_url)
        self.assertTrue(Service.objects.filter(pk=self.service.pk).exists())
        self.assertContains(
            self.client.get(self.list_url),
            'Service Airport pickup has request or booking history and cannot be deleted.',
        )

    def test_booking_service_history_blocks_permanent_deletion(self):
        booking = self.create_booking()
        BookingService.objects.create(
            booking=booking,
            service=self.service,
            quantity=1,
            unit_price_snapshot=self.service.price,
        )
        self.client.force_login(self.superuser)

        response = self.client.post(self.delete_url, self.delete_data())

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers['Location'], self.list_url)
        self.assertTrue(Service.objects.filter(pk=self.service.pk).exists())
        self.assertContains(
            self.client.get(self.list_url),
            'Service Airport pickup has request or booking history and cannot be deleted.',
        )

    def test_anonymous_redirect_and_non_superuser_is_denied(self):
        response = self.client.post(self.delete_url, self.delete_data())
        self.assertRedirects(
            response,
            f'{reverse("accounts:login")}?next={self.delete_url}',
        )

        self.client.force_login(self.customer)
        response = self.client.post(self.delete_url, self.delete_data())

        self.assertEqual(response.status_code, 403)
        self.assertTrue(Service.objects.filter(pk=self.service.pk).exists())

    def test_get_request_never_deletes_service(self):
        self.client.force_login(self.superuser)

        response = self.client.get(self.delete_url, {'record_id': self.service.pk})

        self.assertEqual(response.status_code, 405)
        self.assertTrue(Service.objects.filter(pk=self.service.pk).exists())

    def test_post_requires_csrf(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.superuser)

        response = csrf_client.post(self.delete_url, self.delete_data())

        self.assertEqual(response.status_code, 403)
        self.assertTrue(Service.objects.filter(pk=self.service.pk).exists())

    def test_confirmation_modal_targets_service_and_cancel_does_not_submit(self):
        self.client.force_login(self.superuser)

        response = self.client.get(self.list_url)

        self.assertContains(
            response,
            f'data-modal-open="del-modal" data-record-id="{self.service.pk}"',
        )
        self.assertContains(response, 'data-confirm-text="Permanently delete Airport pickup?')
        self.assertContains(response, f'action="{self.delete_url}"')
        self.assertContains(response, 'name="csrfmiddlewaretoken"')
        self.assertContains(response, 'type="button" data-modal-close>Cancel</button>')
        self.assertContains(response, 'type="submit">Confirm Delete</button>')
        self.assertContains(response, 'id="del-modal"')
        self.assertTrue(Service.objects.filter(pk=self.service.pk).exists())

    def test_invalid_service_id_is_not_accepted(self):
        self.client.force_login(self.superuser)

        response = self.client.post(self.delete_url, {'record_id': 'not-an-id'})

        self.assertEqual(response.status_code, 404)
        self.assertTrue(Service.objects.filter(pk=self.service.pk).exists())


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


class GuestServiceRequestViewTests(TestCase):
    def setUp(self):
        self.url = reverse('guest_services')
        self.customer = User.objects.create_user('guest-services@example.com', 'Customer-pass-92!')
        self.other_customer = User.objects.create_user('other-services@example.com', 'Customer-pass-92!')
        self.staff = User.objects.create_user(
            'service-staff@example.com', 'Staff-pass-92!', role=User.Role.ADMIN,
        )
        self.check_in_staff = User.objects.create_superuser(
            'service-checkin@example.com', 'Admin-pass-92!',
        )
        self.service = Service.objects.create(name='Harbor Laundry', price='240.00')
        self.unavailable_service = Service.objects.create(
            name='Paused Spa', price='900.00', is_available=False,
        )
        self.stay = self.make_stay(self.customer, 'GS-101', 1)
        self.foreign_stay = self.make_stay(self.other_customer, 'GS-102', 5)

    def make_stay(self, customer, room_number, start_day):
        room = Room.objects.create(room_number=room_number, nightly_rate='250.00', capacity=2)
        booking = Booking.objects.create(
            customer=customer, room=room, check_in=date(2027, 5, start_day),
            check_out=date(2027, 5, start_day + 2), guest_count=1,
            nightly_rate_snapshot='250.00', status=Booking.Status.CONFIRMED,
        )
        now = timezone.now()
        return Stay.objects.create(
            booking=booking, segment_start_date=booking.check_in,
            segment_end_date=booking.check_out, status=Stay.Status.CHECKED_IN,
            actual_check_in_at=now, checked_in_by=self.check_in_staff,
            identity_verified_at=now, identity_verified_by=self.check_in_staff,
            identity_verification_method='Government ID',
        )

    def post_request(self, stay=None, **extra):
        return self.client.post(self.url, {
            'stay': (stay or self.stay).pk,
            'service_id': self.service.pk,
            'quantity': '2',
            'guest_note': 'Please collect after lunch',
            **extra,
        })

    def test_guest_services_requires_customer_with_eligible_stay(self):
        response = self.client.get(self.url)
        self.assertRedirects(response, f'{reverse("accounts:login")}?next={self.url}')

        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(self.url).status_code, 403)

        self.client.force_login(self.customer)
        no_stay_customer = User.objects.create_user('no-stay-services@example.com', 'Customer-pass-92!')
        self.client.force_login(no_stay_customer)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_customer_submission_uses_existing_workflow_and_price_snapshot(self):
        self.client.force_login(self.customer)

        response = self.post_request()

        self.assertRedirects(response, f'{self.url}?stay={self.stay.pk}')
        service_request = ServiceRequest.objects.get(stay=self.stay)
        self.assertEqual(service_request.service, self.service)
        self.assertEqual(service_request.quantity, 2)
        self.assertEqual(str(service_request.unit_price_snapshot), '240.00')
        self.assertEqual(service_request.guest_note, 'Please collect after lunch')

    def test_submission_cannot_use_another_customers_stay(self):
        self.client.force_login(self.customer)

        response = self.post_request(stay=self.foreign_stay)

        self.assertEqual(response.status_code, 403)
        self.assertFalse(ServiceRequest.objects.exists())

    def test_positive_quantity_and_available_service_are_validated(self):
        self.client.force_login(self.customer)
        for quantity in ('0', '-1', '2.5', 'abc'):
            with self.subTest(quantity=quantity):
                response = self.post_request(quantity=quantity)
                self.assertEqual(response.status_code, 400)
        response = self.post_request(service_id=self.unavailable_service.pk)
        self.assertEqual(response.status_code, 400)
        self.assertFalse(ServiceRequest.objects.exists())

    def test_active_checkout_blocks_submission(self):
        CheckoutRequest.objects.create(stay=self.stay)
        self.client.force_login(self.customer)

        response = self.post_request()

        self.assertEqual(response.status_code, 400)
        self.assertFalse(ServiceRequest.objects.exists())

    def test_history_is_scoped_to_selected_eligible_stay(self):
        another_stay = self.make_stay(self.customer, 'GS-103', 9)
        selected_request = ServiceRequest.objects.create(
            stay=self.stay, service=self.service, quantity=1, unit_price_snapshot='200.00',
        )
        another_request = ServiceRequest.objects.create(
            stay=another_stay, service=self.service, quantity=1, unit_price_snapshot='210.00',
        )
        foreign_request = ServiceRequest.objects.create(
            stay=self.foreign_stay, service=self.service, quantity=1, unit_price_snapshot='220.00',
        )
        self.client.force_login(self.customer)

        response = self.client.get(self.url, {'stay': self.stay.pk})

        self.assertEqual(list(response.context['service_requests']), [selected_request])
        self.assertEqual(response.context['service_requests'][0].total, 200)
        self.assertContains(response, 'Harbor Laundry')
        self.assertContains(response, 'Requested')
        self.assertNotIn(another_request, response.context['service_requests'])
        self.assertNotIn(foreign_request, response.context['service_requests'])

    def test_multiple_eligible_stays_can_be_selected(self):
        another_stay = self.make_stay(self.customer, 'GS-104', 13)
        self.client.force_login(self.customer)

        response = self.client.get(self.url, {'stay': another_stay.pk})

        self.assertEqual(response.context['active_stay'], another_stay)
        self.assertContains(response, f'value="{self.stay.pk}"')
        self.assertContains(response, f'value="{another_stay.pk}"')

\r\n