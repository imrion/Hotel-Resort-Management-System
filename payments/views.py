from decimal import Decimal
from urllib.parse import urlencode
from uuid import uuid4

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import CharField, Q, Value
from django.db.models.functions import Concat
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views import View

from bookings.models import Booking
from bookings.workflows import guest_checked_in_stays
from accounts.models import User
from core.permissions import SuperuserRequiredMixin
from payments.billing import calculate_booking_folio
from payments.models import PaymentTransaction
from payments.services import record_cash_receipt, verify_payment_transaction

from .forms import AdminBillFilterForm, AdminPaymentVerificationForm, CashReceiptForm


class PaymentHistoryView(LoginRequiredMixin, View):
    template_name = 'payments/payments.html'
    login_url = 'accounts:login'

    def get(self, request):
        if request.user.role != User.Role.CUSTOMER:
            raise PermissionDenied

        bookings = list(Booking.objects.filter(customer=request.user).select_related('room'))
        for booking in bookings:
            booking.folio = calculate_booking_folio(booking)
        transactions = PaymentTransaction.objects.filter(
            booking__customer=request.user,
        ).select_related('booking', 'stay')
        stays = list(guest_checked_in_stays(request.user))
        stay_id = request.GET.get('stay')
        active_stay = next((stay for stay in stays if str(stay.pk) == stay_id), None)
        if stay_id and active_stay is None:
            raise Http404('Eligible Stay not found')
        if active_stay is None and stays:
            active_stay = stays[0]
        return render(request, self.template_name, {
            'bookings': bookings,
            'transactions': transactions,
            'stays': stays,
            'active_stay': active_stay,
            'stay_booking_folio': calculate_booking_folio(active_stay.booking) if active_stay else None,
        })


class AdminBillListView(SuperuserRequiredMixin, View):
    template_name = 'admin/admin-bills.html'

    def get(self, request):
        filter_form = AdminBillFilterForm(request.GET)
        bookings = Booking.objects.select_related('customer', 'room').prefetch_related('payment_transactions')
        if filter_form.is_valid():
            query = filter_form.cleaned_data['q'].strip()
            status = filter_form.cleaned_data['status']
            if query:
                search_filter = (
                    Q(customer_full_name__icontains=query)
                    | Q(customer__first_name__icontains=query)
                    | Q(customer__last_name__icontains=query)
                    | Q(customer__email__icontains=query)
                    | Q(customer__phone__icontains=query)
                    | Q(room__room_number__icontains=query)
                    | Q(payment_transactions__external_reference__icontains=query)
                )
                if query.isascii() and query.isdecimal() and len(query) <= 19:
                    booking_id = int(query)
                    if 0 < booking_id <= 2**63 - 1:
                        search_filter |= Q(pk=booking_id)
                bookings = bookings.annotate(
                    customer_full_name=Concat(
                        'customer__first_name', Value(' '), 'customer__last_name',
                        output_field=CharField(),
                    ),
                ).filter(search_filter).distinct()
            if status:
                bookings = bookings.filter(financial_status=status)
        else:
            bookings = bookings.none()

        for booking in bookings:
            booking.folio = calculate_booking_folio(booking)
            transactions = list(booking.payment_transactions.all())
            booking.pending_transactions = [
                entry for entry in transactions
                if entry.status == PaymentTransaction.Status.PENDING
            ]
            booking.pending_cash_amount = sum((
                entry.amount for entry in booking.pending_transactions
                if entry.method == PaymentTransaction.Method.CASH
                and entry.transaction_type in (
                    PaymentTransaction.TransactionType.ADVANCE,
                    PaymentTransaction.TransactionType.FINAL_BILL,
                )
            ), Decimal('0.00'))
            booking.has_verified_payment = any(
                entry.transaction_type != PaymentTransaction.TransactionType.REFUND
                and entry.status == PaymentTransaction.Status.PAID
                for entry in transactions
            )

        return render(request, self.template_name, {
            'bookings': bookings,
            'filter_form': filter_form,
            'cash_submission_key': uuid4(),
        })


class AdminCashReceiptView(SuperuserRequiredMixin, View):
    def post(self, request):
        form = CashReceiptForm(request.POST)
        if not form.is_valid():
            messages.error(request, ' '.join(str(error) for errors in form.errors.values() for error in errors))
            return redirect('admin_bill_list')
        data = form.cleaned_data
        try:
            entry, created = record_cash_receipt(
                booking_id=data['booking'].pk, amount=data['amount'],
                transaction_type=data['transaction_type'], idempotency_key=data['idempotency_key'],
                reference=data['reference'],
                physical_receipt_number=data['physical_receipt_number'],
            )
        except ValidationError as exc:
            messages.error(request, ' '.join(exc.messages))
            return redirect('admin_bill_list')
        messages.success(request, f'Cash receipt {"recorded" if created else "already recorded"} for Booking #{entry.booking_id}. Pending verification.')
        return redirect(f'{reverse("admin_bill_list")}?{urlencode({"q": entry.booking_id})}')


class AdminPaymentVerificationView(SuperuserRequiredMixin, View):
    def post(self, request, transaction_id):
        form = AdminPaymentVerificationForm(request.POST)
        if not form.is_valid():
            messages.error(request, 'Choose whether to accept or fail the pending transaction.')
            return self._redirect(request)

        try:
            entry, _folio = verify_payment_transaction(
                transaction_id=transaction_id,
                staff_user=request.user,
                accepted=form.cleaned_data['accepted'] == 'yes',
                note=form.cleaned_data['note'].strip(),
            )
        except PaymentTransaction.DoesNotExist as exc:
            raise Http404('Payment transaction not found') from exc
        except ValidationError as exc:
            messages.error(request, ' '.join(exc.messages))
        else:
            if entry.transaction_type == PaymentTransaction.TransactionType.REFUND:
                outcome = 'Refund verified' if entry.status == PaymentTransaction.Status.REFUNDED else 'Refund declined'
            else:
                outcome = 'Payment verified' if entry.status == PaymentTransaction.Status.PAID else 'Payment marked failed'
            messages.success(request, f'{outcome} for Booking #{entry.booking_id}.')
        return self._redirect(request)

    @staticmethod
    def _redirect(request):
        query = {
            key: request.POST.get(key, '').strip()
            for key in ('q', 'status')
            if request.POST.get(key, '').strip()
        }
        list_url = reverse('admin_bill_list')
        return redirect(f'{list_url}?{urlencode(query)}' if query else list_url)
