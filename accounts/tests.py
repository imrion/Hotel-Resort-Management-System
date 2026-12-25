from django.db import IntegrityError, transaction
from django.test import Client, RequestFactory, TestCase, override_settings
from django.contrib.auth import authenticate
from django.urls import reverse
from django.utils import timezone
from unittest.mock import patch

from bookings.models import Booking, Stay
from core.views import custom_403
from accounts.forms import CustomerRegistrationForm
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


class AdminCustomerListTests(TestCase):
    def setUp(self):
        self.url = reverse('accounts:admin_customer_list')
        self.superuser = User.objects.create_superuser('admin-list@example.com', 'safe-test-password')
        self.customer = User.objects.create_user(
            'customer-list@example.com',
            'safe-test-password',
            first_name='Amina',
            last_name='Rahman',
            phone='01700000000',
        )

    def test_superuser_can_view_database_backed_customer_list(self):
        self.client.force_login(self.superuser)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Amina Rahman')
        self.assertContains(response, self.customer.email)
        self.assertContains(response, '01700000000')
        self.assertContains(response, '0')
        self.assertNotContains(response, 'rahim@example.com')
        self.assertEqual(response.context['customers'].count(), 1)

    def test_anonymous_customer_list_request_redirects_to_login(self):
        response = self.client.get(self.url)

        self.assertRedirects(response, f'{reverse("accounts:login")}?next={self.url}')

    @override_settings(DEBUG=False, ALLOWED_HOSTS=['testserver'])
    def test_authenticated_non_superuser_is_denied(self):
        self.client.force_login(self.customer)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

    def test_only_customer_role_users_are_listed(self):
        User.objects.create_user(
            'application-admin@example.com',
            'safe-test-password',
            role=User.Role.ADMIN,
        )
        self.client.force_login(self.superuser)

        response = self.client.get(self.url)

        self.assertEqual(response.context['customers'].count(), 1)
        self.assertContains(response, self.customer.email)
        self.assertNotContains(response, 'application-admin@example.com')

    def test_search_matches_name_email_and_phone(self):
        self.client.force_login(self.superuser)

        for query in ('Amina', 'customer-list@example.com', '01700000000'):
            with self.subTest(query=query):
                response = self.client.get(self.url, {'q': query})
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, self.customer.email)
                self.assertEqual(response.context['filter_form']['q'].value(), query)

    def test_search_with_no_matches_shows_empty_state(self):
        self.client.force_login(self.superuser)

        response = self.client.get(self.url, {'q': 'missing-customer'})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'No customers found')
        self.assertEqual(response.context['customers'].count(), 0)

    def test_booking_count_comes_from_customer_bookings(self):
        room = Room.objects.create(
            room_number='CUST-101',
            room_type='Garden',
            nightly_rate='1200.00',
            capacity=2,
        )
        Booking.objects.create(
            customer=self.customer,
            room=room,
            check_in=timezone.localdate(),
            check_out=timezone.localdate() + timezone.timedelta(days=1),
            guest_count=1,
            nightly_rate_snapshot='1200.00',
        )
        self.client.force_login(self.superuser)

        response = self.client.get(self.url)

        self.assertEqual(response.context['customers'][0].booking_count, 1)
        self.assertContains(response, '<td class="num">1</td>', html=True)

    def test_sidebar_links_to_customer_list_and_marks_it_active(self):
        self.client.force_login(self.superuser)

        response = self.client.get(self.url)

        self.assertContains(response, f'href="{self.url}"')
        self.assertContains(response, '<a href="/accounts/admin/" aria-current="page">Customers</a>', html=True)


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
        self.assertIn(f'href="{reverse("accounts:login")}"', nav)

    def test_customer_and_admin_navigation_are_distinct(self):
        self.client.force_login(self.customer)
        nav = self.navbar()
        self.assertIn('Open profile menu', nav)
        self.assertIn(f'href="{reverse("accounts:profile")}"', nav)
        self.assertIn('My Bookings <span>(coming soon)</span>', nav)
        self.assertIn('action="/accounts/logout/"', nav)
        self.assertIn('method="post"', nav)
        self.assertIn('csrfmiddlewaretoken', nav)
        self.assertNotIn('Guest Dashboard', nav)
        self.assertNotIn('Admin dashboard', nav)
        self.client.force_login(self.admin)
        nav = self.navbar()
        self.assertIn(f'href="{reverse("admin_dashboard")}"', nav)
        self.assertIn('Admin dashboard', nav)
        self.assertNotIn(f'href="{reverse("admin:index")}"', nav)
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
            self.assertNotIn('/test-application-admin/', nav)
            self.assertNotIn('Admin dashboard', nav)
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


class CustomerRegistrationTests(TestCase):
    register_url = '/accounts/register/'

    def valid_data(self, **overrides):
        return {
            'email': 'new-customer@example.com',
            'first_name': 'New',
            'last_name': 'Customer',
            'phone': '01234567890',
            'password1': 'Correct-Horse-Battery-92!',
            'password2': 'Correct-Horse-Battery-92!',
            **overrides,
        }

    def test_registration_creates_hashed_customer_logs_in_and_redirects_home(self):
        response = self.client.post(self.register_url, self.valid_data())
        self.assertRedirects(response, reverse('home'), fetch_redirect_response=False)
        user = User.objects.get(email='new-customer@example.com')
        self.assertEqual(user.role, User.Role.CUSTOMER)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertNotEqual(user.password, 'Correct-Horse-Battery-92!')
        self.assertTrue(user.check_password('Correct-Horse-Battery-92!'))
        self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)
        self.assertContains(self.client.get(reverse('home')), 'Your Saltwind account is ready')
        nav = self.client.get(reverse('home')).content.decode().split('<nav id="main-nav"', 1)[1].split('</nav>', 1)[0]
        self.assertIn('Open profile menu', nav)
        self.assertNotIn('Guest Dashboard', nav)

    def test_invalid_password_and_confirmation_are_rejected(self):
        mismatch = self.client.post(self.register_url, self.valid_data(password2='Different-Password-92!'))
        self.assertEqual(mismatch.status_code, 400)
        self.assertContains(mismatch, 'The two password fields didn’t match', status_code=400)
        for password in ('12345678', 'password', 'short'):
            with self.subTest(password=password):
                response = self.client.post(self.register_url, self.valid_data(
                    email=f'{password}@example.com', password1=password, password2=password,
                ))
                self.assertEqual(response.status_code, 400)
                self.assertFalse(User.objects.filter(email=f'{password}@example.com').exists())

    def test_duplicate_email_case_insensitive_is_rejected(self):
        User.objects.create_user('new-customer@example.com', 'Existing-Password-92!')
        response = self.client.post(self.register_url, self.valid_data(email='NEW-CUSTOMER@EXAMPLE.COM'))
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, 'An account with this email already exists.', status_code=400)
        self.assertEqual(User.objects.filter(email__iexact='new-customer@example.com').count(), 1)

    def test_logout_ends_session_and_redirects_home(self):
        self.client.force_login(User.objects.create_user('logout@example.com', 'Logout-Password-92!'))
        response = self.client.post(reverse('accounts:logout'))
        self.assertRedirects(response, reverse('home'))
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertNotIn('Open profile menu', self.client.get(reverse('home')).content.decode())

    def test_registration_page_and_authenticated_customer_redirect(self):
        response = self.client.get(self.register_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="email"')
        self.assertNotContains(response, 'name="username"')
        self.client.force_login(User.objects.create_user('already@example.com', 'Already-Password-92!'))
        self.assertRedirects(self.client.get(self.register_url), reverse('home'))

    def test_anonymous_nav_create_account_link_opens_registration(self):
        home = self.client.get(reverse('home'))
        registration_url = reverse('accounts:register')
        self.assertContains(home, f'href="{registration_url}"')
        response = self.client.get(registration_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Create your account')
        self.assertFalse(response.wsgi_request.user.is_authenticated)

    def test_authenticated_customer_nav_does_not_show_create_account_link(self):
        customer = User.objects.create_user('nav-customer@example.com', 'Password-for-nav-92!')
        self.client.force_login(customer)
        home = self.client.get(reverse('home'))
        self.assertNotContains(home, f'href="{reverse("accounts:register")}"')
        self.assertContains(home, 'Open profile menu')


class CustomerLoginTests(TestCase):
    login_url = '/accounts/login/'

    def setUp(self):
        self.customer = User.objects.create_user(
            'login-customer@example.com', 'Strong-Login-Password-92!', first_name='Login',
        )

    def test_valid_email_login_creates_session_and_redirects_home(self):
        response = self.client.post(self.login_url, {
            'username': 'LOGIN-CUSTOMER@EXAMPLE.COM',
            'password': 'Strong-Login-Password-92!',
        })
        self.assertRedirects(response, reverse('home'), fetch_redirect_response=False)
        self.assertEqual(int(self.client.session['_auth_user_id']), self.customer.pk)
        home = self.client.get(reverse('home'))
        nav = home.content.decode().split('<nav id="main-nav"', 1)[1].split('</nav>', 1)[0]
        self.assertIn('Open profile menu', nav)
        self.assertNotIn('Log in', nav)
        self.assertNotIn('Guest Dashboard', nav)
        self.assertContains(home, 'You are now signed in.')

    def test_superuser_login_redirects_to_custom_dashboard(self):
        admin = User.objects.create_superuser(
            'dashboard-admin@example.com', 'Strong-Admin-Password-92!',
        )

        response = self.client.post(self.login_url, {
            'username': admin.email,
            'password': 'Strong-Admin-Password-92!',
        })

        self.assertRedirects(response, reverse('admin_dashboard'), fetch_redirect_response=False)
        self.assertEqual(int(self.client.session['_auth_user_id']), admin.pk)
        home = self.client.get(reverse('home'))
        nav = home.content.decode().split('<nav id="main-nav"', 1)[1].split('</nav>', 1)[0]
        self.assertIn(f'href="{reverse("admin_dashboard")}"', nav)
        self.assertEqual(self.client.get(reverse('admin_dashboard')).status_code, 200)
        self.assertEqual(self.client.get(reverse('admin:index')).status_code, 200)

    def test_invalid_credentials_show_login_error_without_403(self):
        response = self.client.post(self.login_url, {
            'username': self.customer.email, 'password': 'wrong-password',
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'correct email address and password', status_code=200)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_inactive_customer_cannot_login(self):
        self.customer.is_active = False
        self.customer.save(update_fields=['is_active'])
        response = self.client.post(self.login_url, {
            'username': self.customer.email, 'password': 'Strong-Login-Password-92!',
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'correct email address and password', status_code=200)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_safe_next_is_honored_and_external_next_is_rejected(self):
        response = self.client.post(self.login_url + '?next=/rooms/', {
            'username': self.customer.email, 'password': 'Strong-Login-Password-92!',
        })
        self.assertRedirects(response, reverse('room_list'), fetch_redirect_response=False)
        self.client.logout()
        response = self.client.post(self.login_url + '?next=https://outside.example/', {
            'username': self.customer.email, 'password': 'Strong-Login-Password-92!',
        })
        self.assertRedirects(response, reverse('home'), fetch_redirect_response=False)

    def test_authenticated_customer_is_sent_home_without_reauthentication(self):
        self.client.force_login(self.customer)
        response = self.client.get(self.login_url)
        self.assertRedirects(response, reverse('home'))
        self.assertEqual(int(self.client.session['_auth_user_id']), self.customer.pk)

    def test_admin_role_is_not_accepted_by_customer_login(self):
        admin = User.objects.create_user(
            'app-admin@example.com', 'Strong-Admin-Password-92!', role=User.Role.ADMIN,
        )
        response = self.client.post(self.login_url, {
            'username': admin.email, 'password': 'Strong-Admin-Password-92!',
        })
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_login_and_logout_require_csrf_tokens(self):
        client = Client(enforce_csrf_checks=True)
        client.get(self.login_url)
        token = client.cookies['csrftoken'].value
        credentials = {
            'username': self.customer.email,
            'password': 'Strong-Login-Password-92!',
        }
        self.assertEqual(client.post(self.login_url, credentials).status_code, 403)
        credentials['csrfmiddlewaretoken'] = token
        self.assertEqual(client.post(self.login_url, credentials).status_code, 302)

        client.get(reverse('home'))
        token = client.cookies['csrftoken'].value
        logout_url = reverse('accounts:logout')
        self.assertEqual(client.post(logout_url).status_code, 403)
        response = client.post(logout_url, {'csrfmiddlewaretoken': token})
        self.assertRedirects(response, reverse('home'))
        self.assertNotIn('_auth_user_id', client.session)

    @override_settings(DEBUG=False, ALLOWED_HOSTS=['testserver'])
    def test_missing_page_uses_custom_404(self):
        response = self.client.get('/no-such-public-page/')
        self.assertEqual(response.status_code, 404)
        self.assertContains(response, 'We could not find that page', status_code=404)

    def test_forbidden_page_uses_custom_403(self):
        response = custom_403(RequestFactory().get('/forbidden/'), PermissionError('forbidden'))
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, 'You do not have access to this page', status_code=403)


class CustomerProfileTests(TestCase):
    profile_url = '/accounts/profile/'

    def setUp(self):
        self.customer = User.objects.create_user(
            'profile-customer@example.com',
            'Profile-Password-92!',
            first_name='Amina',
            last_name='Rahman',
            phone='01700000000',
        )

    def test_profile_requires_login(self):
        response = self.client.get(self.profile_url)
        self.assertRedirects(response, f'{reverse("accounts:login")}?next={self.profile_url}')

    def test_profile_displays_only_authenticated_customer_data(self):
        other = User.objects.create_user(
            'other-customer@example.com', 'Other-Password-92!', first_name='Other', last_name='Person',
        )
        self.client.force_login(self.customer)
        response = self.client.get(self.profile_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Amina')
        self.assertContains(response, 'Rahman')
        self.assertContains(response, self.customer.email)
        self.assertContains(response, '01700000000')
        self.assertNotContains(response, other.email)
        self.assertNotIn('email', response.context['form'].fields)
        self.assertContains(response, 'readonly')

    def test_customer_can_update_only_own_editable_fields(self):
        other = User.objects.create_user(
            'other-customer@example.com', 'Other-Password-92!', first_name='Other', last_name='Person',
            phone='01800000000',
        )
        self.client.force_login(self.customer)
        response = self.client.post(self.profile_url, {
            'first_name': 'Amina Updated',
            'last_name': 'Karim',
            'phone': '01911111111',
            'user_id': other.pk,
            'email': other.email,
            'role': User.Role.ADMIN,
        })
        self.assertRedirects(response, reverse('accounts:profile'))
        self.customer.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual(
            (self.customer.first_name, self.customer.last_name, self.customer.phone),
            ('Amina Updated', 'Karim', '01911111111'),
        )
        self.assertEqual(self.customer.email, 'profile-customer@example.com')
        self.assertEqual(self.customer.role, User.Role.CUSTOMER)
        self.assertEqual((other.first_name, other.last_name, other.phone), ('Other', 'Person', '01800000000'))

    def test_invalid_profile_values_are_not_saved(self):
        self.client.force_login(self.customer)
        response = self.client.post(self.profile_url, {
            'first_name': 'N' * 151,
            'last_name': 'Changed',
            'phone': '1' * 33,
        })
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, 'Ensure this value has at most 150 characters', status_code=400)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.first_name, 'Amina')
        self.assertEqual(self.customer.last_name, 'Rahman')
        self.assertEqual(self.customer.phone, '01700000000')

    @override_settings(DEBUG=False, ALLOWED_HOSTS=['testserver'])
    def test_non_customer_cannot_access_customer_profile(self):
        admin = User.objects.create_user(
            'profile-admin@example.com', 'Profile-Admin-92!', role=User.Role.ADMIN,
        )
        self.client.force_login(admin)
        response = self.client.get(self.profile_url)
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, 'You do not have access to this page', status_code=403)
