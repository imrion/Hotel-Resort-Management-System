from django.db import IntegrityError, transaction
from django.test import TestCase
from django.contrib.auth import authenticate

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
