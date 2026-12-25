from django.db.models import CharField, Q, Value
from django.db.models.functions import Concat
from django.shortcuts import render
from django.views import View

from core.permissions import SuperuserRequiredMixin
from payments.billing import calculate_booking_folio

from .forms import AdminBookingListFilterForm
from .models import Booking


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
