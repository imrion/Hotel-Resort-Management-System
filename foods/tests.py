from django.test import Client, TestCase
from django.test import override_settings
from django.urls import reverse
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.utils import timezone
from datetime import date
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from accounts.models import User
from bookings.models import Booking, CheckoutRequest, Stay
from rooms.models import Room
from services.models import Service, ServiceRequest

from .models import Food, FoodOrder, FoodOrderItem


class GuestFoodOrderingTests(TestCase):
    def setUp(self):
        self.customer = User.objects.create_user('guest-food@example.com', 'safe-test-password')
        self.other_customer = User.objects.create_user('other-food@example.com', 'safe-test-password')
        self.admin = User.objects.create_superuser('food-staff@example.com', 'safe-test-password')
        self.room = Room.objects.create(room_number='GF-101', nightly_rate='250.00', capacity=2)
        self.food = Food.objects.create(name='Coastal Soup', category='Lunch', price='120.00')
        self.unavailable_food = Food.objects.create(
            name='Unavailable Tart', category='Dessert', price='90.00', is_available=False,
        )
        self.order_url = reverse('guest_food_order')
        self.history_url = reverse('guest_orders')

    def make_stay(self, customer):
        booking = Booking.objects.create(
            customer=customer, room=self.room, check_in=date(2027, 3, 10),
            check_out=date(2027, 3, 12), guest_count=1,
            nightly_rate_snapshot='250.00', status=Booking.Status.CONFIRMED,
        )
        now = timezone.now()
        return Stay.objects.create(
            booking=booking, segment_start_date=booking.check_in,
            segment_end_date=booking.check_out, status=Stay.Status.CHECKED_IN,
            actual_check_in_at=now, checked_in_by=self.admin,
            identity_verified_at=now, identity_verified_by=self.admin,
            identity_verification_method='Government ID',
        )

    def test_order_uses_existing_workflow_and_price_snapshot(self):
        stay = self.make_stay(self.customer)
        self.client.force_login(self.customer)

        response = self.client.post(self.order_url, {
            'stay': stay.pk, f'quantity_{self.food.pk}': '2', 'guest_note': 'No chilli',
        })

        self.assertRedirects(response, f'{self.history_url}?stay={stay.pk}')
        order = FoodOrder.objects.get(stay=stay)
        item = order.items.get(food=self.food)
        self.assertEqual(item.quantity, 2)
        self.assertEqual(str(item.unit_price_snapshot), '120.00')

    def test_order_page_loads_versioned_guest_portal_script(self):
        stay = self.make_stay(self.customer)
        self.client.force_login(self.customer)

        response = self.client.get(self.order_url, {'stay': stay.pk})

        self.assertContains(
            response,
            '/static/js/guest-portal.js?v=guest-order-checkout-20261225',
        )

    def test_invalid_quantity_and_unavailable_food_are_rejected(self):
        stay = self.make_stay(self.customer)
        self.client.force_login(self.customer)
        for quantity in ('abc', '-1', '1.5', '0'):
            with self.subTest(quantity=quantity):
                response = self.client.post(self.order_url, {
                    'stay': stay.pk, f'quantity_{self.food.pk}': quantity,
                })
                self.assertEqual(response.status_code, 400)
        response = self.client.post(self.order_url, {
            'stay': stay.pk, f'quantity_{self.unavailable_food.pk}': '1',
        })
        self.assertEqual(response.status_code, 400)
        self.assertFalse(FoodOrder.objects.filter(stay=stay).exists())

    def test_ordering_requires_an_owned_eligible_stay_and_customer(self):
        other_stay = self.make_stay(self.other_customer)
        self.client.force_login(self.customer)
        response = self.client.post(self.order_url, {
            'stay': other_stay.pk, f'quantity_{self.food.pk}': '1',
        })
        self.assertEqual(response.status_code, 403)
        self.assertFalse(FoodOrder.objects.exists())

        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.order_url).status_code, 403)
        self.assertEqual(self.client.get(self.history_url).status_code, 403)

    def test_history_is_only_for_selected_eligible_stay(self):
        selected = self.make_stay(self.customer)
        other = self.make_stay(self.customer)
        foreign = self.make_stay(self.other_customer)
        selected_order = FoodOrder.objects.create(stay=selected)
        other_order = FoodOrder.objects.create(stay=other)
        foreign_order = FoodOrder.objects.create(stay=foreign)
        for order in (selected_order, other_order, foreign_order):
            FoodOrderItem.objects.create(
                order=order, food=self.food, quantity=1, unit_price_snapshot='120.00',
            )
        self.client.force_login(self.customer)

        response = self.client.get(self.history_url, {'stay': selected.pk})

        self.assertEqual(list(response.context['orders']), [selected_order])
        self.assertContains(response, 'Coastal Soup')
        self.assertContains(response, 'Total: BDT 120.00')
        self.assertNotContains(response, f'Order #{other_order.pk}')
        self.assertNotContains(response, f'Order #{foreign_order.pk}')

    def test_customer_sees_staff_note_on_owned_order(self):
        stay = self.make_stay(self.customer)
        FoodOrder.objects.create(stay=stay, staff_note='Preparing your meal.')
        self.client.force_login(self.customer)

        response = self.client.get(self.history_url, {'stay': stay.pk})

        self.assertContains(response, 'Preparing your meal.')

    def test_active_checkout_still_blocks_order_submission(self):
        stay = self.make_stay(self.customer)
        CheckoutRequest.objects.create(stay=stay)
        self.client.force_login(self.customer)

        page = self.client.get(self.order_url, {'stay': stay.pk})
        self.assertTrue(page.context['orders_paused'])
        self.assertContains(page, 'Food orders are paused while a checkout request is active')

        response = self.client.post(self.order_url, {
            'stay': stay.pk, f'quantity_{self.food.pk}': '1',
        })

        self.assertEqual(response.status_code, 400)
        self.assertFalse(FoodOrder.objects.filter(stay=stay).exists())


class AdminGuestRequestsTests(TestCase):
    def setUp(self):
        self.url = reverse('admin_guest_requests')
        self.admin = User.objects.create_superuser('guest-requests-admin@example.com', 'Admin-pass-92!')
        self.customer = User.objects.create_user('guest-requests-customer@example.com', 'Customer-pass-92!')
        self.room = Room.objects.create(room_number='GR-204', nightly_rate='300.00', capacity=2)
        self.food = Food.objects.create(name='Bay Noodles', category='Dinner', price='450.00')
        booking = Booking.objects.create(
            customer=self.customer, room=self.room, check_in=date(2027, 4, 1),
            check_out=date(2027, 4, 3), guest_count=1, nightly_rate_snapshot='300.00',
            status=Booking.Status.CONFIRMED,
        )
        self.stay = Stay.objects.create(
            booking=booking, segment_start_date=booking.check_in,
            segment_end_date=booking.check_out,
        )
        self.order = FoodOrder.objects.create(stay=self.stay)
        FoodOrderItem.objects.create(
            order=self.order, food=self.food, quantity=2, unit_price_snapshot='375.00',
        )

    def make_service_request(self, **kwargs):
        service = Service.objects.create(name='Laundry', price='300.00')
        return ServiceRequest.objects.create(
            stay=self.stay, service=service, quantity=2, unit_price_snapshot='250.00', **kwargs,
        )

    def test_service_listing_and_independent_status_filter(self):
        requested = self.make_service_request()
        approved = ServiceRequest.objects.create(
            stay=self.stay, service=requested.service, quantity=1,
            unit_price_snapshot='250.00', status=ServiceRequest.Status.APPROVED,
        )
        self.client.force_login(self.admin)
        response = self.client.get(self.url)
        self.assertEqual(list(response.context['service_requests']), [requested])
        self.assertEqual(response.context['service_requests'][0].total, 500)
        self.assertContains(response, 'Laundry')
        self.assertContains(response, '500.00')
        response = self.client.get(self.url, {'service_status': 'APPROVED', 'status': 'ALL'})
        self.assertEqual(list(response.context['service_requests']), [approved])
        self.assertEqual(response.context['selected_status'], 'ALL')

    def test_service_transition_and_invalid_transition(self):
        service_request = self.make_service_request()
        self.client.force_login(self.admin)
        payload = {
            'request_type': 'service', 'service_request_id': service_request.pk,
            'new_status': 'APPROVED', 'staff_note': 'Scheduled',
        }
        self.assertEqual(self.client.post(self.url, payload).status_code, 302)
        service_request.refresh_from_db()
        self.assertEqual(service_request.status, ServiceRequest.Status.APPROVED)
        self.assertEqual(service_request.staff_note, 'Scheduled')
        self.assertEqual(service_request.processed_by, self.admin)
        self.client.post(self.url, {**payload, 'new_status': 'REJECTED'})
        service_request.refresh_from_db()
        self.assertEqual(service_request.status, ServiceRequest.Status.APPROVED)

    def test_service_access_and_checkout_freeze(self):
        service_request = self.make_service_request()
        payload = {
            'request_type': 'service', 'service_request_id': service_request.pk,
            'new_status': 'APPROVED',
        }
        self.client.force_login(self.customer)
        self.assertEqual(self.client.post(self.url, payload).status_code, 403)
        CheckoutRequest.objects.create(stay=self.stay, status=CheckoutRequest.Status.BILL_REVIEWED)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.post(self.url, payload).status_code, 302)
        service_request.refresh_from_db()
        self.assertEqual(service_request.status, ServiceRequest.Status.REQUESTED)

    def test_checkout_requests_are_listed_with_workflow_actions(self):
        checkout = CheckoutRequest.objects.create(stay=self.stay)
        self.client.force_login(self.admin)

        response = self.client.get(self.url)

        self.assertEqual(list(response.context['checkouts']), [checkout])
        self.assertContains(response, 'GR-204')
        self.assertContains(response, reverse(
            'admin_checkout_review_bill',
            args=[self.stay.booking_id, self.stay.pk, checkout.pk],
        ))
        self.assertContains(response, 'Balance due')

    def test_admin_access_is_superuser_only(self):
        anonymous = self.client.get(self.url)
        self.assertRedirects(anonymous, f'{reverse("accounts:login")}?next={self.url}')
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_default_pending_listing_shows_order_details_and_snapshot_total(self):
        self.client.force_login(self.admin)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['orders']), [self.order])
        self.assertEqual(response.context['selected_status'], FoodOrder.Status.PENDING)
        self.assertEqual(response.context['orders'][0].total, 750)
        self.assertContains(response, 'guest-requests-customer@example.com')
        self.assertContains(response, 'GR-204')
        self.assertContains(response, 'Bay Noodles')
        self.assertContains(response, '375.00')
        self.assertContains(response, '750.00')

    def test_all_status_filter_lists_orders_across_statuses(self):
        accepted = FoodOrder.objects.create(stay=self.stay, status=FoodOrder.Status.ACCEPTED)
        self.client.force_login(self.admin)

        response = self.client.get(self.url, {'status': 'ALL'})

        self.assertEqual(set(response.context['orders']), {self.order, accepted})

    def test_valid_transition_uses_existing_workflow(self):
        self.client.force_login(self.admin)

        response = self.client.post(self.url, {
            'order_id': self.order.pk, 'new_status': FoodOrder.Status.ACCEPTED,
            'status_filter': 'ALL', 'staff_note': 'Confirmed by kitchen',
        })

        self.assertRedirects(response, f'{self.url}?status=ALL')
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, FoodOrder.Status.ACCEPTED)
        self.assertEqual(self.order.processed_by, self.admin)
        self.assertEqual(self.order.staff_note, 'Confirmed by kitchen')
        self.assertIsNotNone(self.order.processed_at)

    def test_invalid_transition_does_not_change_order(self):
        self.client.force_login(self.admin)

        response = self.client.post(self.url, {
            'order_id': self.order.pk, 'new_status': FoodOrder.Status.DELIVERED,
        })

        self.assertRedirects(response, self.url)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, FoodOrder.Status.PENDING)

    def test_reviewed_checkout_folio_blocks_order_transition(self):
        CheckoutRequest.objects.create(stay=self.stay, status=CheckoutRequest.Status.BILL_REVIEWED)
        self.client.force_login(self.admin)

        response = self.client.post(self.url, {
            'order_id': self.order.pk, 'new_status': FoodOrder.Status.ACCEPTED,
        })

        self.assertRedirects(response, self.url)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, FoodOrder.Status.PENDING)

    def test_transition_form_is_csrf_protected(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)

        response = client.post(self.url, {
            'order_id': self.order.pk, 'new_status': FoodOrder.Status.ACCEPTED,
        })

        self.assertEqual(response.status_code, 403)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, FoodOrder.Status.PENDING)


class AdminFoodListTests(TestCase):
    def setUp(self):
        self.url = reverse('admin_food_list')
        self.superuser = User.objects.create_superuser('food-list-admin@example.com', 'Admin-pass-92!')
        self.customer = User.objects.create_user('food-list-customer@example.com', 'Customer-pass-92!')

    def create_food(self, name, category='', description='', is_available=True, price='250.00'):
        return Food.objects.create(
            name=name,
            category=category,
            description=description,
            price=price,
            is_available=is_available,
        )

    def test_superuser_sees_database_foods_and_active_sidebar_link(self):
        food = self.create_food('Garden Soup', 'Soup', 'Seasonal vegetables')
        self.client.force_login(self.superuser)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'admin/admin-foods.html')
        self.assertEqual(list(response.context['foods']), [food])
        self.assertContains(response, 'Garden Soup')
        self.assertContains(response, '250')
        self.assertContains(response, 'Available')
        self.assertContains(response, f'href="{self.url}" aria-current="page">Food menu</a>')
        self.assertContains(response, 'Add food item')
        self.assertContains(response, f'href="{reverse("admin_food_edit", args=[food.pk])}">Edit</a>')
        self.assertContains(response, 'data-modal-open="del-modal"')
        self.assertNotContains(response, 'Hilsa Curry Set')

    def test_anonymous_user_is_redirected_to_login(self):
        response = self.client.get(self.url)

        self.assertRedirects(response, f'{reverse("accounts:login")}?next={self.url}')

    @override_settings(DEBUG=False, ALLOWED_HOSTS=['testserver'])
    def test_authenticated_non_superuser_receives_403(self):
        self.client.force_login(self.customer)

        response = self.client.get(self.url)

        self.assertContains(response, 'You do not have access to this page', status_code=403)

    def test_search_matches_name_category_and_description(self):
        by_name = self.create_food('Citrus Tart', 'Dessert', 'Buttery pastry')
        by_category = self.create_food('Garden Bowl', 'Coastal brunch', 'Fresh greens')
        by_description = self.create_food('Evening Plate', 'Dinner', 'Harbor harvest special')
        self.client.force_login(self.superuser)

        for query, expected in (
            ('citrus tart', by_name),
            ('coastal brunch', by_category),
            ('harbor harvest', by_description),
        ):
            with self.subTest(query=query):
                response = self.client.get(self.url, {'q': query})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(list(response.context['foods']), [expected])
                self.assertContains(response, f'value="{query}"')

    def test_available_and_unavailable_filters_use_is_available(self):
        available = self.create_food('Available dish', is_available=True)
        unavailable = self.create_food('Unavailable dish', is_available=False)
        self.client.force_login(self.superuser)

        for value, expected in (('available', available), ('unavailable', unavailable)):
            with self.subTest(availability=value):
                response = self.client.get(self.url, {'availability': value})
                self.assertEqual(list(response.context['foods']), [expected])
                self.assertContains(response, f'<option value="{value}" selected>')
                self.assertContains(response, expected.name)

    def test_search_and_availability_filters_combine(self):
        available = self.create_food('Soup of the day', 'Lunch', is_available=True)
        unavailable = self.create_food('Soup special', 'Lunch', is_available=False)
        self.create_food('Available dessert', 'Dessert', is_available=True)
        self.client.force_login(self.superuser)

        response = self.client.get(self.url, {'q': 'soup', 'availability': 'unavailable'})

        self.assertEqual(list(response.context['foods']), [unavailable])
        self.assertContains(response, unavailable.name)
        self.assertNotContains(response, available.name)
        self.assertContains(response, 'value="soup"')
        self.assertContains(response, '<option value="unavailable" selected>')

    def test_empty_results_show_empty_state_and_preserve_filters(self):
        self.create_food('Garden Soup', 'Soup')
        self.client.force_login(self.superuser)

        response = self.client.get(self.url, {'q': 'missing dish', 'availability': 'unavailable'})

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context['foods'])
        self.assertContains(response, 'No food items found')
        self.assertContains(response, 'value="missing dish"')
        self.assertContains(response, '<option value="unavailable" selected>')


class AdminFoodCreateTests(TestCase):
    def setUp(self):
        self.media_dir = self.enterContext(TemporaryDirectory())
        self.enterContext(override_settings(MEDIA_ROOT=self.media_dir))
        self.url = reverse('admin_food_form')
        self.list_url = reverse('admin_food_list')
        self.superuser = User.objects.create_superuser('food-create-admin@example.com', 'Admin-pass-92!')
        self.customer = User.objects.create_user('food-create-customer@example.com', 'Customer-pass-92!')

    @staticmethod
    def make_image(name='dish.png'):
        buffer = BytesIO()
        Image.new('RGB', (2, 2), 'orange').save(buffer, format='PNG')
        return SimpleUploadedFile(name, buffer.getvalue(), content_type='image/png')

    def valid_data(self, **overrides):
        return {
            'name': 'Coastal Prawn Bowl',
            'category': 'Lunch',
            'description': 'Prawns with seasonal greens',
            'price': '825.50',
            'is_available': 'on',
            **overrides,
        }

    def test_superuser_can_open_add_form_with_csrf_and_optional_image(self):
        self.client.force_login(self.superuser)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'admin/admin-food-form.html')
        self.assertContains(response, 'enctype="multipart/form-data"')
        self.assertContains(response, 'name="csrfmiddlewaretoken"')
        self.assertContains(response, 'rooms/room-image-preview.js')
        self.assertNotContains(response, 'name="image" type="file" required')
        for field in ('name', 'category', 'description', 'price', 'is_available', 'image'):
            self.assertContains(response, f'name="{field}"')

    def test_anonymous_user_is_redirected_to_login(self):
        response = self.client.get(self.url)

        self.assertRedirects(response, f'{reverse("accounts:login")}?next={self.url}')

    @override_settings(DEBUG=False, ALLOWED_HOSTS=['testserver'])
    def test_authenticated_non_superuser_receives_403(self):
        self.client.force_login(self.customer)

        response = self.client.post(self.url, self.valid_data())

        self.assertContains(response, 'You do not have access to this page', status_code=403)
        self.assertFalse(Food.objects.exists())

    def test_valid_post_without_image_creates_food_redirects_and_shows_message(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.superuser)
        form_response = csrf_client.get(self.url)
        csrf_token = csrf_client.cookies['csrftoken'].value

        response = csrf_client.post(
            self.url,
            self.valid_data(),
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers['Location'], self.list_url)
        food = Food.objects.get(name='Coastal Prawn Bowl')
        self.assertEqual(food.category, 'Lunch')
        self.assertEqual(str(food.price), '825.50')
        self.assertTrue(food.is_available)
        self.assertFalse(food.image)
        self.assertContains(csrf_client.get(self.list_url), 'Food item was created successfully.')
        self.assertEqual(form_response.status_code, 200)

    def test_required_and_invalid_values_show_field_errors_and_preserve_input(self):
        self.client.force_login(self.superuser)

        response = self.client.post(self.url, self.valid_data(name='', price='-1'))

        self.assertEqual(response.status_code, 400)
        self.assertFalse(Food.objects.exists())
        self.assertContains(response, 'name', status_code=400)
        self.assertContains(response, 'price', status_code=400)
        self.assertContains(response, 'value="Lunch"', status_code=400)
        self.assertContains(response, 'value="-1"', status_code=400)

    def test_optional_image_upload_is_saved_on_the_food_record(self):
        self.client.force_login(self.superuser)

        response = self.client.post(
            self.url,
            {**self.valid_data(), 'image': self.make_image()},
        )

        self.assertEqual(response.status_code, 302)
        food = Food.objects.get(name='Coastal Prawn Bowl')
        self.assertTrue(food.image.name.startswith('foods/'))
        self.assertTrue((Path(self.media_dir) / food.image.name).is_file())

    def test_post_without_csrf_token_is_rejected(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.superuser)

        response = csrf_client.post(self.url, self.valid_data())

        self.assertEqual(response.status_code, 403)
        self.assertFalse(Food.objects.exists())


class AdminFoodEditTests(TestCase):
    def setUp(self):
        self.media_dir = self.enterContext(TemporaryDirectory())
        self.enterContext(override_settings(MEDIA_ROOT=self.media_dir))
        self.superuser = User.objects.create_superuser('food-edit-admin@example.com', 'Admin-pass-92!')
        self.customer = User.objects.create_user('food-edit-customer@example.com', 'Customer-pass-92!')
        self.food = Food.objects.create(
            name='Garden Noodles',
            category='Lunch',
            description='Handmade noodles and greens',
            price='450.00',
            is_available=True,
        )
        self.url = reverse('admin_food_edit', args=[self.food.pk])
        self.list_url = reverse('admin_food_list')

    @staticmethod
    def make_image(name, color):
        buffer = BytesIO()
        Image.new('RGB', (2, 2), color).save(buffer, format='PNG')
        return SimpleUploadedFile(name, buffer.getvalue(), content_type='image/png')

    def edit_data(self, **overrides):
        return {
            'name': 'Updated Garden Noodles',
            'category': 'Dinner',
            'description': 'Updated seasonal noodles',
            'price': '525.75',
            'is_available': 'on',
            **overrides,
        }

    def test_superuser_get_prefills_selected_food_values_and_current_image(self):
        self.food.image = self.make_image('current.png', 'green')
        self.food.save()
        self.client.force_login(self.superuser)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'admin/admin-food-form.html')
        self.assertContains(response, 'Edit food item')
        self.assertContains(response, 'value="Garden Noodles"')
        self.assertContains(response, 'value="Lunch"')
        self.assertContains(response, 'value="450.00"')
        self.assertContains(response, self.food.image.url)

    def test_anonymous_redirect_and_non_superuser_403(self):
        response = self.client.get(self.url)
        self.assertRedirects(response, f'{reverse("accounts:login")}?next={self.url}')

        self.client.force_login(self.customer)
        response = self.client.post(self.url, self.edit_data())

        self.assertEqual(response.status_code, 403)
        self.food.refresh_from_db()
        self.assertEqual(self.food.name, 'Garden Noodles')

    def test_successful_update_changes_only_selected_food_and_shows_message(self):
        other_food = Food.objects.create(name='Rice Pudding', price='180.00')
        self.client.force_login(self.superuser)

        response = self.client.post(self.url, self.edit_data())

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers['Location'], self.list_url)
        self.food.refresh_from_db()
        other_food.refresh_from_db()
        self.assertEqual(self.food.name, 'Updated Garden Noodles')
        self.assertEqual(self.food.category, 'Dinner')
        self.assertEqual(str(self.food.price), '525.75')
        self.assertEqual(other_food.name, 'Rice Pudding')
        self.assertContains(self.client.get(self.list_url), 'Food item Updated Garden Noodles was updated successfully.')

    def test_replacement_image_is_saved(self):
        self.food.image = self.make_image('current.png', 'green')
        self.food.save()
        old_image_name = self.food.image.name
        self.client.force_login(self.superuser)

        response = self.client.post(
            self.url,
            {**self.edit_data(), 'image': self.make_image('replacement.png', 'blue')},
        )

        self.assertEqual(response.status_code, 302)
        self.food.refresh_from_db()
        self.assertNotEqual(self.food.image.name, old_image_name)
        self.assertTrue((Path(self.media_dir) / self.food.image.name).is_file())

    def test_no_new_image_preserves_existing_image(self):
        self.food.image = self.make_image('current.png', 'green')
        self.food.save()
        image_name = self.food.image.name
        self.client.force_login(self.superuser)

        response = self.client.post(self.url, self.edit_data())

        self.assertEqual(response.status_code, 302)
        self.food.refresh_from_db()
        self.assertEqual(self.food.image.name, image_name)

    def test_invalid_update_preserves_submitted_values_and_database_record(self):
        self.client.force_login(self.superuser)

        response = self.client.post(self.url, self.edit_data(name='Invalid revised name', price='-1'))

        self.assertEqual(response.status_code, 400)
        self.assertContains(response, 'name="name"', status_code=400)
        self.assertContains(response, 'name="price"', status_code=400)
        self.assertContains(response, 'value="Invalid revised name"', status_code=400)
        self.food.refresh_from_db()
        self.assertEqual(self.food.name, 'Garden Noodles')
        self.assertEqual(str(self.food.price), '450.00')

    def test_nonexistent_food_id_returns_404(self):
        self.client.force_login(self.superuser)
        missing_url = reverse('admin_food_edit', args=[999999])

        self.assertEqual(self.client.get(missing_url).status_code, 404)
        self.assertEqual(self.client.post(missing_url, self.edit_data()).status_code, 404)


class AdminFoodDeleteTests(TestCase):
    def setUp(self):
        self.url = reverse('admin_food_delete')
        self.list_url = reverse('admin_food_list')
        self.superuser = User.objects.create_superuser('food-delete-admin@example.com', 'Admin-pass-92!')
        self.customer = User.objects.create_user('food-delete-customer@example.com', 'Customer-pass-92!')
        self.food = Food.objects.create(name='Coconut Pudding', category='Dessert', price='220.00')

    def order_item_for(self, food):
        guest = User.objects.create_user('food-delete-guest@example.com', 'Guest-pass-92!')
        room = Room.objects.create(room_number='FD-101', nightly_rate='100.00', capacity=2)
        booking = Booking.objects.create(
            customer=guest,
            room=room,
            check_in=date(2026, 12, 20),
            check_out=date(2026, 12, 22),
            guest_count=1,
            nightly_rate_snapshot='100.00',
        )
        stay = Stay.objects.create(
            booking=booking,
            segment_start_date=booking.check_in,
            segment_end_date=booking.check_out,
        )
        order = FoodOrder.objects.create(stay=stay)
        return FoodOrderItem.objects.create(
            order=order,
            food=food,
            quantity=2,
            unit_price_snapshot='199.50',
        )

    def test_superuser_can_permanently_delete_food_without_order_history(self):
        self.client.force_login(self.superuser)

        response = self.client.post(self.url, {'record_id': self.food.pk})

        self.assertRedirects(response, self.list_url, fetch_redirect_response=False)
        self.assertFalse(Food.objects.filter(pk=self.food.pk).exists())
        self.assertContains(self.client.get(self.list_url), 'Food item Coconut Pudding was permanently deleted.')

    def test_order_history_blocks_deletion_and_preserves_item_and_snapshot(self):
        order_item = self.order_item_for(self.food)
        self.client.force_login(self.superuser)

        response = self.client.post(self.url, {
            'record_id': self.food.pk,
            'q': 'Coconut',
            'availability': 'available',
        })

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers['Location'], f'{self.list_url}?q=Coconut&availability=available')
        self.assertTrue(Food.objects.filter(pk=self.food.pk).exists())
        order_item.refresh_from_db()
        self.assertEqual(order_item.food_id, self.food.pk)
        self.assertEqual(str(order_item.unit_price_snapshot), '199.50')
        self.assertTrue(self.food.is_available)
        self.assertContains(
            self.client.get(response.headers['Location']),
            'has order history and cannot be deleted',
        )

    def test_get_never_deletes_food(self):
        self.client.force_login(self.superuser)

        response = self.client.get(self.url, {'record_id': self.food.pk})

        self.assertEqual(response.status_code, 405)
        self.assertTrue(Food.objects.filter(pk=self.food.pk).exists())

    def test_anonymous_and_non_superuser_cannot_delete(self):
        response = self.client.post(self.url, {'record_id': self.food.pk})
        self.assertRedirects(response, f'{reverse("accounts:login")}?next={self.url}')
        self.assertTrue(Food.objects.filter(pk=self.food.pk).exists())

        self.client.force_login(self.customer)
        response = self.client.post(self.url, {'record_id': self.food.pk})
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Food.objects.filter(pk=self.food.pk).exists())

    def test_invalid_and_missing_ids_are_handled_as_not_found(self):
        self.client.force_login(self.superuser)

        for food_id in ('not-an-id', '0', '999999', '9' * 5000):
            with self.subTest(food_id=food_id):
                response = self.client.post(self.url, {'record_id': food_id})
                self.assertEqual(response.status_code, 404)
        self.assertTrue(Food.objects.filter(pk=self.food.pk).exists())

    def test_confirmation_modal_uses_csrf_protected_post_and_loaded_interactions(self):
        self.client.force_login(self.superuser)

        response = self.client.get(self.list_url)

        self.assertContains(response, f'action="{self.url}"')
        self.assertContains(response, 'id="del-modal"')
        self.assertContains(response, 'data-modal-open="del-modal"')
        self.assertContains(response, 'data-modal-close')
        self.assertContains(response, 'Confirm Delete')
        self.assertContains(response, 'Cancel')
        self.assertContains(response, 'method="post"')
        self.assertContains(response, 'name="csrfmiddlewaretoken"')
        self.assertContains(response, '/static/js/interactions.js')
        self.assertNotContains(response, 'Deactivate')

    def test_delete_post_without_csrf_token_is_rejected(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.superuser)

        response = csrf_client.post(self.url, {'record_id': self.food.pk})

        self.assertEqual(response.status_code, 403)
        self.assertTrue(Food.objects.filter(pk=self.food.pk).exists())


class FoodModelTests(TestCase):
    def test_food_defaults_to_available(self):
        food = Food.objects.create(name='Tea', price='80.00')

        self.assertTrue(food.is_available)

    def test_food_price_cannot_be_negative(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Food.objects.create(name='Invalid item', price='-1.00')

    def test_food_order_ownership_flows_through_stay_booking_customer(self):
        guest = User.objects.create_user('guest@example.com', 'safe-test-password')
        room = Room.objects.create(room_number='F-101', nightly_rate='100.00', capacity=2)
        booking = Booking.objects.create(
            customer=guest, room=room, check_in=date(2026, 12, 20),
            check_out=date(2026, 12, 22), guest_count=1, nightly_rate_snapshot='100.00',
        )
        stay = Stay.objects.create(
            booking=booking, segment_start_date=booking.check_in, segment_end_date=booking.check_out,
        )
        food = Food.objects.create(name='Tea', price='80.00')
        order = FoodOrder.objects.create(stay=stay)
        FoodOrderItem.objects.create(
            order=order, food=food, quantity=2, unit_price_snapshot='75.00',
        )

        self.assertEqual(order.stay.booking.customer, guest)
        self.assertEqual(order.items.get().unit_price_snapshot, food.order_items.get().unit_price_snapshot)

    def test_food_order_item_quantity_and_price_are_constrained(self):
        food = Food.objects.create(name='Coffee', price='90.00')
        guest = User.objects.create_user('guest@example.com', 'safe-test-password')
        room = Room.objects.create(room_number='F-102', nightly_rate='100.00', capacity=2)
        booking = Booking.objects.create(
            customer=guest, room=room, check_in=date(2026, 12, 20),
            check_out=date(2026, 12, 22), guest_count=1, nightly_rate_snapshot='100.00',
        )
        stay = Stay.objects.create(
            booking=booking, segment_start_date=booking.check_in, segment_end_date=booking.check_out,
        )
        order = FoodOrder.objects.create(stay=stay)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                FoodOrderItem.objects.create(
                    order=order, food=food, quantity=0, unit_price_snapshot='90.00',
                )


class PublicFoodMenuTests(TestCase):
    def test_category_filter_returns_only_matching_available_foods(self):
        soup = Food.objects.create(name='Garden Soup', category='Soup', price=100)
        dessert = Food.objects.create(name='Fruit Bowl', category='Dessert', price=200)
        Food.objects.create(name='Old Soup', category='Soup', price=80, is_available=False)
        menu = reverse('food_menu')

        for category, expected in (
            ('', [soup, dessert]),
            ('Soup', [soup]),
            ('Dessert', [dessert]),
            ('Missing', []),
        ):
            with self.subTest(category=category):
                response = self.client.get(menu, {'category': category})
                self.assertEqual(response.status_code, 200)
                self.assertCountEqual(response.context['foods'], expected)
                self.assertNotContains(response, 'Old Soup')
                if not expected:
                    self.assertContains(response, 'No dishes available')
                    self.assertContains(response, 'value="Missing" selected')

    def test_admin_changes_are_reflected_on_public_menu(self):
        admin = User.objects.create_superuser(
            email='food-admin@example.com', password='test-password',
        )
        self.client.force_login(admin)
        data = {
            'name': 'Garden Soup',
            'category': 'Soup',
            'description': 'Seasonal vegetables',
            'price': '250.00',
            'is_available': 'on',
        }
        response = self.client.post(reverse('admin:foods_food_add'), data)
        self.assertEqual(response.status_code, 302)
        food = Food.objects.get(name='Garden Soup')
        menu = reverse('food_menu')
        self.assertContains(self.client.get(menu), 'Garden Soup')
        self.assertContains(self.client.get(menu, {'category': 'Soup'}), 'Garden Soup')
        self.assertNotContains(self.client.get(menu, {'category': 'Dessert'}), 'Garden Soup')

        data.update(name='Seasonal Soup', price='325.00')
        response = self.client.post(reverse('admin:foods_food_change', args=[food.pk]), data)
        self.assertEqual(response.status_code, 302)
        self.assertContains(self.client.get(menu), 'Seasonal Soup')
        self.assertContains(self.client.get(menu), '325')

        data.pop('is_available')
        response = self.client.post(reverse('admin:foods_food_change', args=[food.pk]), data)
        self.assertEqual(response.status_code, 302)
        response = self.client.get(menu)
        self.assertNotContains(response, 'Seasonal Soup')
        self.assertContains(response, 'No dishes available')


class FoodImageUploadTests(TestCase):
    def setUp(self):
        self.media_dir = self.enterContext(TemporaryDirectory())
        self.enterContext(override_settings(MEDIA_ROOT=self.media_dir))
        self.admin = User.objects.create_superuser('image-admin@example.com', 'test-password')
        self.client.force_login(self.admin)

    @staticmethod
    def make_image(name, color):
        buffer = BytesIO()
        Image.new('RGB', (2, 2), color).save(buffer, format='PNG')
        return SimpleUploadedFile(name, buffer.getvalue(), content_type='image/png')

    def test_admin_upload_and_replace_appears_on_menu(self):
        data = {
            'name': 'Garden Soup', 'category': 'Soup', 'description': 'Vegetables',
            'price': '250.00', 'is_available': 'on',
            'image': self.make_image('first.png', 'green'),
        }
        response = self.client.post(reverse('admin:foods_food_add'), data)
        self.assertEqual(response.status_code, 302)
        food = Food.objects.get(name='Garden Soup')
        original_path = food.image.name
        self.assertTrue(original_path.startswith('foods/'))
        self.assertTrue((Path(self.media_dir) / original_path).is_file())
        self.assertContains(self.client.get(reverse('food_menu')), food.image.url)

        change_url = reverse('admin:foods_food_change', args=[food.pk])
        self.assertContains(self.client.get(change_url), food.image.url)
        data['image'] = self.make_image('second.png', 'blue')
        response = self.client.post(change_url, data)
        self.assertEqual(response.status_code, 302)
        food.refresh_from_db()
        self.assertNotEqual(food.image.name, original_path)
        self.assertTrue((Path(self.media_dir) / original_path).is_file())
        self.assertTrue((Path(self.media_dir) / food.image.name).is_file())
        self.assertContains(self.client.get(reverse('food_menu')), food.image.url)

    def test_food_without_image_uses_placeholder(self):
        Food.objects.create(name='Tea', price='80.00')
        self.assertContains(self.client.get(reverse('food_menu')), 'Food image unavailable')
