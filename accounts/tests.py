from django.db import IntegrityError, transaction
from django.test import TestCase
from django.contrib.auth import authenticate
from django.urls import reverse
from django.utils import timezone
from unittest.mock import patch

from bookings.models import Booking, Stay
from bookings.templatetags.guest_navigation import has_eligible_guest_stay
from rooms.models import Room

from .models import User


class UserManagerTests(TestCase):
    def test_authenticates_with_case_insensitive_email(self):
        User.objects.create_user('guest@example.com', 'safe-test-password')

        authenticated = authenticate(
            email='GUEST@EXAMPLE.COM',
            password='safe-test-password',
        )

        self.assertIsNotNone(authenticated)
        self.assertEqual(authenticated.email, 'guest@example.com')

    def test_create_user_normalizes_email_and_sets_customer_role(self):
        user = User.objects.create_user('  Guest@Example.com  ', 'safe-test-password')

        self.assertEqual(user.email, 'guest@example.com')
        self.assertEqual(user.role, User.Role.CUSTOMER)
        self.assertFalse(user.is_staff)
        self.assertTrue(user.check_password('safe-test-password'))

    def test_email_is_case_insensitively_unique(self):
        User.objects.create_user('guest@example.com', 'safe-test-password')

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                User.objects.create_user('GUEST@example.com', 'another-password')

    def test_business_role_does_not_grant_django_staff_access(self):
        user = User.objects.create_user(
            'operator@example.com',
            'safe-test-password',
            role=User.Role.ADMIN,
        )

        self.assertEqual(user.role, User.Role.ADMIN)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_create_superuser_sets_separate_django_permissions(self):
        user = User.objects.create_superuser('admin@example.com', 'safe-test-password')

        self.assertEqual(user.role, User.Role.ADMIN)
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)


class PublicNavbarTests(TestCase):
    def setUp(self):
        self.customer = User.objects.create_user('customer@example.com', 'test-password')
        self.admin = User.objects.create_superuser('admin@example.com', 'test-password')

    def navbar(self):
        response = self.client.get(reverse('home'))
        self.assertEqual(response.status_code, 200)
        return response.content.decode().split('<nav id="main-nav"', 1)[1].split('</nav>', 1)[0]

    def test_logged_out_order_and_unavailable_auth_routes(self):
        nav = self.navbar()
        labels = ['Home', 'Rooms', 'Dining', 'Book now', 'Log in', 'Create account']
        self.assertEqual([nav.index(label) for label in labels], sorted(nav.index(label) for label in labels))
        self.assertNotIn('Open profile menu', nav)
        self.assertIn('disabled>Log in', nav)

    def test_customer_and_admin_navigation_are_distinct(self):
        self.client.force_login(self.customer)
        nav = self.navbar()
        self.assertIn('Open profile menu', nav)
        self.assertNotIn('Guest Dashboard', nav)
        self.assertNotIn('Admin dashboard', nav)
        self.client.force_login(self.admin)
        nav = self.navbar()
        self.assertNotIn('Admin dashboard', nav)
        self.assertNotIn(reverse('admin:index'), nav)
        self.assertNotIn('Open profile menu', nav)
        self.assertNotIn('Guest Dashboard', nav)
        self.assertEqual(self.client.get(reverse('admin:index')).status_code, 200)

    def test_django_staff_session_does_not_show_customer_navigation(self):
        staff = User.objects.create_user('staff@example.com', 'test-password', is_staff=True)
        self.client.force_login(staff)
        nav = self.navbar()
        self.assertNotIn('Open profile menu', nav)
        self.assertNotIn('Guest Dashboard', nav)
        self.assertNotIn('Admin dashboard', nav)

    def test_application_admin_uses_only_application_dashboard_when_available(self):
        app_admin = User.objects.create_user('operator@example.com', 'test-password', role=User.Role.ADMIN)
        self.client.force_login(app_admin)
        original_reverse = reverse

        def with_application_dashboard(name, *args, **kwargs):
            return '/test-application-admin/' if name == 'admin_dashboard' else original_reverse(name, *args, **kwargs)

        with patch('django.urls.reverse', side_effect=with_application_dashboard):
            nav = self.navbar()
            self.assertIn('/test-application-admin/', nav)
            self.assertNotIn(reverse('admin:index'), nav)
            self.assertNotIn('Open profile menu', nav)

    def test_guest_link_requires_owned_confirmed_checked_in_stay(self):
        room = Room.objects.create(room_number='N-1', room_type='Garden', capacity=2, nightly_rate=1000)
        booking = Booking.objects.create(customer=self.customer, room=room, check_in='2027-01-01',
                                         check_out='2027-01-03', guest_count=1, nightly_rate_snapshot=1000,
                                         status=Booking.Status.CONFIRMED)
        stay = Stay.objects.create(booking=booking, segment_start_date='2027-01-01',
                                   segment_end_date='2027-01-03')
        self.assertFalse(has_eligible_guest_stay(self.customer))
        now = timezone.now()
        Stay.objects.filter(pk=stay.pk).update(
            status=Stay.Status.CHECKED_IN, actual_check_in_at=now, checked_in_by=self.admin,
            identity_verified_at=now, identity_verified_by=self.admin, identity_verification_method='ID',
        )
        self.assertTrue(has_eligible_guest_stay(self.customer))
        self.assertFalse(has_eligible_guest_stay(self.admin))
        self.client.force_login(self.customer)
        original_reverse = reverse

        def with_dashboard(name, *args, **kwargs):
            return '/test-dashboard/' if name == 'guest_dashboard' else original_reverse(name, *args, **kwargs)

        with patch('django.urls.reverse', side_effect=with_dashboard):
            self.assertIn('Guest Dashboard', self.navbar())
            Booking.objects.filter(pk=booking.pk).update(status=Booking.Status.CANCELLED)
            self.assertNotIn('Guest Dashboard', self.navbar())
