from django.test import TestCase, override_settings
from django.urls import reverse
from django.core.files.uploadedfile import SimpleUploadedFile
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from accounts.models import User
from bookings.models import Booking
from payments.models import PaymentTransaction
from datetime import datetime, time, timedelta
from django.utils import timezone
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

    def test_homepage_service_carousel_renders_uploaded_images_and_keeps_fallback(self):
        image_buffer = BytesIO()
        Image.new('RGB', (3, 2), 'teal').save(image_buffer, format='PNG')
        upload = SimpleUploadedFile('spa.png', image_buffer.getvalue(), content_type='image/png')

        with TemporaryDirectory() as media_dir, override_settings(MEDIA_ROOT=media_dir):
            with_image = Service.objects.create(
                name='Uploaded spa image', price='1800.00', image=upload,
            )
            without_image = Service.objects.create(name='Image-free laundry', price='200.00')

            response = self.client.get(reverse('home'))

            self.assertEqual(response.status_code, 200)
            self.assertEqual(list(response.context['services']), [without_image, with_image])
            self.assertContains(
                response,
                f'<img src="{with_image.image.url}" alt="{with_image.name}" loading="lazy" />',
            )
            self.assertContains(response, f'aria-label="Image unavailable for {without_image.name}"')
            self.assertEqual(response.content.count(b'class="service-card__image-placeholder"'), 1)
            self.assertTrue(with_image.image.url.startswith('/media/services/'))
            self.assertTrue((Path(media_dir) / with_image.image.name).is_file())

    def test_homepage_shows_empty_state_when_no_services_are_available(self):
        Service.objects.create(name='Unavailable item', price='100.00', is_available=False)

        response = self.client.get(reverse('home'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Guest services will appear here soon.')
        self.assertNotContains(response, 'Unavailable item')


class AdminDashboardAccessTests(TestCase):
    def setUp(self):
        self.dashboard_url = reverse('admin_dashboard')
        self.customer = User.objects.create_user('dashboard-customer@example.com', 'Customer-pass-92!')
        self.superuser = User.objects.create_superuser('dashboard-root@example.com', 'Root-pass-92!')

    def test_anonymous_user_is_redirected_to_login(self):
        response = self.client.get(self.dashboard_url)

        self.assertRedirects(
            response,
            f'{reverse("accounts:login")}?next={self.dashboard_url}',
        )

    @override_settings(DEBUG=False, ALLOWED_HOSTS=['testserver'])
    def test_authenticated_customer_receives_custom_forbidden_response(self):
        self.client.force_login(self.customer)

        response = self.client.get(self.dashboard_url)

        self.assertContains(response, 'You do not have access to this page', status_code=403)

    def test_only_superuser_can_render_custom_dashboard(self):
        self.client.force_login(self.superuser)

        response = self.client.get(self.dashboard_url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'admin/admin-dashboard.html')

    def test_builtin_admin_remains_independent(self):
        self.client.force_login(self.customer)
        response = self.client.get(reverse('admin:index'))
        self.assertRedirects(
            response,
            f'{reverse("admin:login")}?next={reverse("admin:index")}',
        )

        self.client.force_login(self.superuser)
        self.assertEqual(self.client.get(reverse('admin:index')).status_code, 200)


class AdminDashboardDataTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('metrics-admin@example.com', 'test-password')
        self.customer = User.objects.create_user('metrics-guest@example.com', 'test-password')
        self.today = timezone.localdate()
        self.url = reverse('admin_dashboard')
        self.client.force_login(self.admin)

    def room(self, number, status=Room.OperationalStatus.ACTIVE):
        return Room.objects.create(room_number=number, room_type='Suite', capacity=2,
                                   nightly_rate='100.00', operational_status=status)

    def booking(self, room, status=Booking.Status.CONFIRMED, start=None, end=None, **kwargs):
        return Booking.objects.create(
            customer=self.customer, room=room, status=status,
            check_in=start or self.today, check_out=end or self.today + timedelta(days=2),
            guest_count=1, nightly_rate_snapshot='100.00', **kwargs,
        )

    def test_counts_availability_and_notifications(self):
        occupied = self.room('D-1')
        free = self.room('D-2')
        self.room('D-3', Room.OperationalStatus.MAINTENANCE)
        self.booking(occupied)
        self.booking(free, start=self.today - timedelta(days=2), end=self.today)
        self.booking(free, status=Booking.Status.PENDING)
        response = self.client.get(self.url)
        ctx = response.context
        self.assertEqual((ctx['total_rooms'], ctx['maintenance_rooms'], ctx['active_rooms']), (3, 1, 2))
        self.assertEqual((ctx['available_rooms'], ctx['total_bookings'], ctx['pending_bookings']), (1, 3, 1))
        self.assertEqual((ctx['admin_pending_bookings'], ctx['admin_unpaid_bookings'],
                          ctx['admin_notification_count']), (1, 2, 3))

    def test_verified_net_collections_months_and_recent_folios(self):
        booking = self.booking(self.room('D-4'))
        now = timezone.now()
        previous = timezone.make_aware(datetime.combine(self.today.replace(day=1) - timedelta(days=1), time(12)))
        paid = PaymentTransaction.objects.create(
            booking=booking, transaction_type=PaymentTransaction.TransactionType.ADVANCE,
            amount='80.00', method=PaymentTransaction.Method.CASH,
            status=PaymentTransaction.Status.PAID, verified_by=self.admin, verified_at=previous,
        )
        PaymentTransaction.objects.create(
            booking=booking, transaction_type=PaymentTransaction.TransactionType.REFUND,
            amount='20.00', method=PaymentTransaction.Method.CASH, refund_of=paid,
            status=PaymentTransaction.Status.REFUNDED, verified_by=self.admin, verified_at=now,
        )
        PaymentTransaction.objects.create(
            booking=booking, transaction_type=PaymentTransaction.TransactionType.FINAL_BILL,
            amount='90.00', method=PaymentTransaction.Method.CASH,
        )
        response = self.client.get(self.url)
        ctx = response.context
        self.assertEqual(ctx['total_revenue'], 60)
        self.assertEqual(ctx['chart_data']['revenue']['values'][-2:], [80.0, -20.0])
        self.assertEqual(sum(ctx['chart_data']['status']['values']), 1)
        self.assertEqual(ctx['recent_bookings'][0].folio['gross_total'], 200)
        self.assertContains(response, self.customer.email)

    def test_empty_dashboard(self):
        response = self.client.get(self.url)
        self.assertEqual(response.context['total_revenue'], 0)
        self.assertEqual(response.context['chart_data']['revenue']['values'], [0] * 6)
        self.assertEqual(response.context['admin_notification_count'], 0)
        self.assertContains(response, 'No recent bookings')
