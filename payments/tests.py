from datetime import date
from decimal import Decimal
import uuid

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.urls import reverse

from accounts.models import User
from bookings.models import Booking, Stay
from payments.models import PaymentTransaction
from payments.services import record_refund
from rooms.models import Room


class PaymentTransactionModelTests(TestCase):
    def setUp(self):
        self.guest = User.objects.create_user('guest@example.com', 'safe-test-password')
        self.room = Room.objects.create(room_number='P-101', nightly_rate='200.00', capacity=2)
        self.booking = Booking.objects.create(
            customer=self.guest, room=self.room,
            check_in=date(2026, 12, 20), check_out=date(2026, 12, 22),
            guest_count=1, nightly_rate_snapshot='200.00',
        )
        self.stay = Stay.objects.create(
            booking=self.booking,
            segment_start_date=self.booking.check_in,
            segment_end_date=self.booking.check_out,
        )

    def test_booking_required_stay_optional_and_same_booking_validated(self):
        transaction_without_stay = PaymentTransaction.objects.create(
            booking=self.booking,
            transaction_type=PaymentTransaction.TransactionType.ADVANCE,
            amount='100.00', method=PaymentTransaction.Method.CASH,
        )
        transaction_with_stay = PaymentTransaction.objects.create(
            booking=self.booking, stay=self.stay,
            transaction_type=PaymentTransaction.TransactionType.FINAL_BILL,
            amount='300.00', method=PaymentTransaction.Method.CARD,
        )

        self.assertIsNone(transaction_without_stay.stay)
        self.assertEqual(transaction_with_stay.stay.booking_id, transaction_with_stay.booking_id)

        other_guest = User.objects.create_user('other@example.com', 'safe-test-password')
        other_room = Room.objects.create(room_number='P-102', nightly_rate='200.00', capacity=2)
        other_booking = Booking.objects.create(
            customer=other_guest, room=other_room,
            check_in=date(2026, 12, 20), check_out=date(2026, 12, 22),
            guest_count=1, nightly_rate_snapshot='200.00',
        )
        invalid = PaymentTransaction(
            booking=other_booking, stay=self.stay,
            transaction_type=PaymentTransaction.TransactionType.ADVANCE,
            amount=Decimal('100.00'), method=PaymentTransaction.Method.CASH,
        )
        with self.assertRaises(ValidationError):
            invalid.full_clean()

    def test_duplicate_idempotency_key_is_rejected(self):
        key = uuid.uuid4()
        PaymentTransaction.objects.create(
            booking=self.booking,
            transaction_type=PaymentTransaction.TransactionType.ADVANCE,
            amount='100.00', method=PaymentTransaction.Method.CASH,
            idempotency_key=key,
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                PaymentTransaction.objects.create(
                    booking=self.booking,
                    transaction_type=PaymentTransaction.TransactionType.ADVANCE,
                    amount='100.00', method=PaymentTransaction.Method.CASH,
                    idempotency_key=key,
                )

    def test_refund_must_link_to_same_booking_payment(self):
        original = PaymentTransaction.objects.create(
            booking=self.booking,
            transaction_type=PaymentTransaction.TransactionType.FINAL_BILL,
            amount='400.00', method=PaymentTransaction.Method.CASH,
        )
        refund = PaymentTransaction(
            booking=self.booking,
            transaction_type=PaymentTransaction.TransactionType.REFUND,
            amount=Decimal('100.00'), method=PaymentTransaction.Method.CASH,
            refund_of=original,
        )
        refund.full_clean()


class AdminBillListTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('bills-admin@example.com', 'Admin-pass-92!')
        self.customer = User.objects.create_user(
            'nadia@example.com', 'Customer-pass-92!',
            first_name='Nadia', last_name='Karim', phone='01700001051',
        )
        self.room = Room.objects.create(room_number='B-401', room_type='Sea View', nightly_rate='5000.00', capacity=2)
        self.booking = self.create_booking()
        self.url = reverse('admin_bill_list')

    def create_booking(self, *, customer=None, financial_status=Booking.FinancialStatus.UNPAID, rate='5000.00'):
        return Booking.objects.create(
            customer=customer or self.customer,
            room=self.room,
            check_in=date(2027, 6, 10),
            check_out=date(2027, 6, 12),
            guest_count=2,
            nightly_rate_snapshot=rate,
            financial_status=financial_status,
        )

    def test_superuser_sees_database_bills_folio_and_active_sidebar_link(self):
        self.client.force_login(self.admin)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'admin/admin-bills.html')
        self.assertEqual(list(response.context['bookings']), [self.booking])
        self.assertContains(response, f'#{self.booking.pk}')
        self.assertContains(response, 'Nadia Karim')
        self.assertContains(response, 'Pending')
        self.assertContains(response, '10000')
        self.assertContains(response, 'Unpaid')
        self.assertContains(response, f'href="{self.url}" aria-current="page">Bills and payments</a>')
        self.assertContains(response, 'No payment submitted')
        self.assertNotContains(response, 'Mark paid')

    def test_cash_receipt_form_uses_existing_folio(self):
        self.client.force_login(self.admin)
        response = self.client.get(self.url)
        self.assertContains(response, 'Cash receipts remain pending until reviewed.')
        self.assertContains(response, 'data-total="10000.00"')
        self.assertContains(response, 'data-paid="0.00"')
        self.assertContains(response, 'data-due="10000.00"')
        self.assertContains(response, 'type="submit">Record Cash Payment')

    def test_anonymous_redirect_and_non_superuser_denial(self):
        response = self.client.get(self.url)
        self.assertRedirects(response, f'{reverse("accounts:login")}?next={self.url}')

        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_pending_transaction_row_uses_actual_transaction_id_and_amount(self):
        payment = PaymentTransaction.objects.create(
            booking=self.booking,
            transaction_type=PaymentTransaction.TransactionType.ADVANCE,
            amount='250.00',
            method=PaymentTransaction.Method.CARD,
            external_reference='CARD-REF-21',
        )
        self.client.force_login(self.admin)

        response = self.client.get(self.url)

        self.assertContains(response, f'action="{reverse("admin_payment_verify", args=[payment.pk])}"')
        self.assertContains(response, 'BDT 250')
        self.assertContains(response, 'Verify paid')
        self.assertContains(response, 'Mark failed')
        self.assertContains(response, 'CARD-REF-21')

    def test_search_matches_booking_reference_guest_fields_room_and_external_reference(self):
        PaymentTransaction.objects.create(
            booking=self.booking,
            transaction_type=PaymentTransaction.TransactionType.ADVANCE,
            amount='100.00',
            method=PaymentTransaction.Method.BANK_TRANSFER,
            external_reference='BANK-REF-542',
        )
        self.client.force_login(self.admin)

        for query in (str(self.booking.pk), 'Nadia', 'Karim', 'Nadia Karim', 'nadia@example.com', '01700001051', 'B-401', 'BANK-REF-542'):
            with self.subTest(query=query):
                response = self.client.get(self.url, {'q': query})
                self.assertEqual(list(response.context['bookings']), [self.booking])
                self.assertContains(response, f'value="{query}"')

    def test_financial_status_filter_and_combined_filter_keep_selected_values(self):
        settled = self.create_booking(financial_status=Booking.FinancialStatus.SETTLED, rate='0.00')
        self.client.force_login(self.admin)

        response = self.client.get(self.url, {'q': 'Nadia', 'status': Booking.FinancialStatus.UNPAID})

        self.assertEqual(list(response.context['bookings']), [self.booking])
        self.assertContains(response, 'value="Nadia"')
        self.assertContains(response, '<option value="UNPAID" selected>Unpaid</option>')
        self.assertNotIn(settled, response.context['bookings'])

    def test_empty_and_invalid_filter_results_show_empty_state(self):
        self.client.force_login(self.admin)

        empty = self.client.get(self.url, {'q': 'not a guest'})
        invalid = self.client.get(self.url, {'status': 'NOT_A_STATUS'})

        self.assertFalse(empty.context['bookings'])
        self.assertContains(empty, 'No bills found')
        self.assertFalse(invalid.context['bookings'])
        self.assertContains(invalid, 'Please enter a valid search and payment status.')


class AdminPaymentVerificationTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('verify-admin@example.com', 'Admin-pass-92!')
        self.customer = User.objects.create_user('verify-customer@example.com', 'Customer-pass-92!')
        self.room = Room.objects.create(room_number='B-402', room_type='Garden Room', nightly_rate='5000.00', capacity=2)
        self.booking = Booking.objects.create(
            customer=self.customer,
            room=self.room,
            check_in=date(2027, 7, 10),
            check_out=date(2027, 7, 12),
            guest_count=2,
            nightly_rate_snapshot='5000.00',
        )
        self.pending_payment = PaymentTransaction.objects.create(
            booking=self.booking,
            transaction_type=PaymentTransaction.TransactionType.FINAL_BILL,
            amount='10000.00',
            method=PaymentTransaction.Method.CASH,
        )
        self.verify_url = reverse('admin_payment_verify', args=[self.pending_payment.pk])

    def test_pending_payment_can_be_verified_and_updates_folio_status(self):
        self.client.force_login(self.admin)

        response = self.client.post(self.verify_url, {'accepted': 'yes', 'note': 'Cash received'}, follow=True)

        self.pending_payment.refresh_from_db()
        self.booking.refresh_from_db()
        self.assertEqual(self.pending_payment.status, PaymentTransaction.Status.PAID)
        self.assertEqual(self.pending_payment.verified_by, self.admin)
        self.assertEqual(self.pending_payment.verification_note, 'Cash received')
        self.assertEqual(self.booking.financial_status, Booking.FinancialStatus.SETTLED)
        self.assertContains(response, f'Payment verified for Booking #{self.booking.pk}.')

    def test_verification_redirect_preserves_list_filters(self):
        self.client.force_login(self.admin)

        response = self.client.post(self.verify_url, {
            'accepted': 'yes', 'q': 'Nadia', 'status': Booking.FinancialStatus.UNPAID,
        })

        self.assertEqual(
            response['Location'],
            f'{reverse("admin_bill_list")}?q=Nadia&status=UNPAID',
        )

    def test_pending_payment_can_be_failed_without_crediting_folio(self):
        self.client.force_login(self.admin)

        self.client.post(self.verify_url, {'accepted': 'no'})

        self.pending_payment.refresh_from_db()
        self.booking.refresh_from_db()
        self.assertEqual(self.pending_payment.status, PaymentTransaction.Status.FAILED)
        self.assertEqual(self.booking.financial_status, Booking.FinancialStatus.UNPAID)

    def test_pending_refund_uses_existing_refund_verification_workflow(self):
        self.client.force_login(self.admin)
        original = self.pending_payment
        self.client.post(self.verify_url, {'accepted': 'yes'})
        original.refresh_from_db()
        refund = record_refund(
            original_transaction=original,
            amount='200.00',
            method=PaymentTransaction.Method.CASH,
            physical_receipt_number='REFUND-TEST',
            idempotency_key=uuid.uuid4(),
        )

        response = self.client.post(
            reverse('admin_payment_verify', args=[refund.pk]),
            {'accepted': 'yes'},
            follow=True,
        )

        refund.refresh_from_db()
        self.assertEqual(refund.status, PaymentTransaction.Status.REFUNDED)
        self.assertContains(response, f'Refund verified for Booking #{self.booking.pk}.')

    def test_verification_requires_superuser_post_and_csrf(self):
        response = self.client.post(self.verify_url, {'accepted': 'yes'})
        self.assertRedirects(response, f'{reverse("accounts:login")}?next={self.verify_url}')

        self.client.force_login(self.customer)
        self.assertEqual(self.client.post(self.verify_url, {'accepted': 'yes'}).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.verify_url).status_code, 405)

        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.admin)
        self.assertEqual(csrf_client.post(self.verify_url, {'accepted': 'yes'}).status_code, 403)
        self.pending_payment.refresh_from_db()
        self.assertEqual(self.pending_payment.status, PaymentTransaction.Status.PENDING)

    def test_invalid_and_repeated_verification_do_not_change_transaction(self):
        self.client.force_login(self.admin)
        invalid = self.client.post(self.verify_url, {'accepted': 'maybe'}, follow=True)
        self.assertContains(invalid, 'Choose whether to accept or fail the pending transaction.')
        self.client.post(self.verify_url, {'accepted': 'yes'})
        repeated = self.client.post(self.verify_url, {'accepted': 'no'}, follow=True)

        self.pending_payment.refresh_from_db()
        self.assertEqual(self.pending_payment.status, PaymentTransaction.Status.PAID)
        self.assertContains(repeated, 'Only pending transactions can be verified.')

    def test_missing_transaction_returns_404(self):
        self.client.force_login(self.admin)

        response = self.client.post(reverse('admin_payment_verify', args=[999999]), {'accepted': 'yes'})

        self.assertEqual(response.status_code, 404)
