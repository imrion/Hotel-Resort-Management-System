from django.db.models import CharField, Q, Value
from django.db.models.functions import Concat
from django.db.models import Prefetch
from django.http import Http404
from django.shortcuts import render
from django.views import View

from core.permissions import SuperuserRequiredMixin
from payments.billing import calculate_booking_folio
from payments.models import PaymentTransaction

from .forms import AdminBookingListFilterForm
from .models import Booking, Stay


class AdminBookingListView(SuperuserRequiredMixin, View):
    template_name = 'admin/admin-bookings.html'

    def get(self, request):
        filter_form = AdminBookingListFilterForm(request.GET)
        bookings = Booking.objects.select_related('customer', 'room').prefetch_related('stays')

        if filter_form.is_valid():
            query = filter_form.cleaned_data['q'].strip()
            status = filter_form.cleaned_data['status']
            stay_status = filter_form.cleaned_data['stay_status']

            if query:
                search_filter = (
                    Q(customer_full_name__icontains=query)
                    | Q(customer__email__icontains=query)
                    | Q(customer__phone__icontains=query)
                    | Q(room__room_number__icontains=query)
                    | Q(room__room_type__icontains=query)
                )
                if query.isascii() and query.isdecimal() and len(query) <= 19:
                    booking_id = int(query)
                    if booking_id <= 2**63 - 1:
                        search_filter |= Q(pk=booking_id)
                bookings = bookings.annotate(
                    customer_full_name=Concat(
                        'customer__first_name', Value(' '), 'customer__last_name',
                        output_field=CharField(),
                    ),
                ).filter(search_filter)
            if status:
                bookings = bookings.filter(status=status)
            if stay_status:
                bookings = bookings.filter(stays__status=stay_status).distinct()
        else:
            bookings = bookings.none()

        for booking in bookings:
            booking.total_amount = calculate_booking_folio(booking)['gross_total']

        return render(request, self.template_name, {
            'bookings': bookings,
            'filter_form': filter_form,
        })


def _booking_query_id(value, label):
    if not value or not value.isascii() or not value.isdecimal() or len(value) > 19:
        raise Http404(f'{label} not found')
    parsed = int(value)
    if not 0 < parsed <= 2**63 - 1:
        raise Http404(f'{label} not found')
    return parsed


class AdminBookingDetailView(SuperuserRequiredMixin, View):
    template_name = 'admin/admin-booking-detail.html'

    def get(self, request):
        booking_id = _booking_query_id(request.GET.get('booking', ''), 'Booking')
        booking = Booking.objects.select_related('customer', 'room').prefetch_related(
            Prefetch(
                'stays',
                queryset=Stay.objects.select_related(
                    'checked_in_by', 'checked_out_by', 'identity_verified_by',
                ),
            ),
            Prefetch(
                'payment_transactions',
                queryset=PaymentTransaction.objects.select_related('stay', 'verified_by', 'refund_of'),
            ),
        ).filter(pk=booking_id).first()
        if booking is None:
            raise Http404('Booking not found')

        stay_id = request.GET.get('stay', '')
        if stay_id:
            requested_stay_id = _booking_query_id(stay_id, 'Stay')
            if not any(stay.pk == requested_stay_id for stay in booking.stays.all()):
                raise Http404('Stay not found for this Booking')

        folio = calculate_booking_folio(booking)
        return render(request, self.template_name, {
            'booking': booking,
            'stays': booking.stays.all(),
            'folio': folio,
            'food_charges': folio['booking_food'] + folio['stay_food'],
            'service_charges': folio['booking_services'] + folio['stay_services'],
            'payment_transactions': booking.payment_transactions.all(),
        })
