from datetime import date, datetime, time, timedelta

from django.db.models import Count, Sum
from django.db.models.functions import TruncMonth
from django.shortcuts import render
from django.utils import timezone
from django.views import View

from .permissions import SuperuserRequiredMixin
from bookings.availability import confirmed_overlaps
from bookings.models import Booking
from payments.billing import (
    VERIFIED_PAYMENT, VERIFIED_REFUND, ZERO, calculate_booking_folio, verified_collection_totals,
)
from payments.models import PaymentTransaction
from rooms.models import Room
from rooms.views import public_rooms
from services.models import Service


class AdminDashboardView(SuperuserRequiredMixin, View):
    def get(self, request):
        today = timezone.localdate()
        rooms = Room.objects.all()
        active_rooms = rooms.filter(operational_status=Room.OperationalStatus.ACTIVE)
        occupied = confirmed_overlaps(today, today + timedelta(days=1)).values('room_id')
        paid, refunds = verified_collection_totals(PaymentTransaction.objects.all())

        # Six calendar months ending in the current month, using verification dates.
        month_index = today.year * 12 + today.month - 1
        months = [
            (index // 12, index % 12 + 1)
            for index in range(month_index - 5, month_index + 1)
        ]
        next_year, next_month = divmod(month_index + 1, 12)
        start = timezone.make_aware(datetime.combine(date(*months[0], 1), time.min))
        end = timezone.make_aware(datetime.combine(date(next_year, next_month + 1, 1), time.min))
        monthly = PaymentTransaction.objects.filter(
            VERIFIED_PAYMENT | VERIFIED_REFUND,
            verified_at__gte=start, verified_at__lt=end,
        ).annotate(month=TruncMonth('verified_at', tzinfo=timezone.get_current_timezone())).values('month').annotate(
            paid=Sum('amount', filter=VERIFIED_PAYMENT), refunds=Sum('amount', filter=VERIFIED_REFUND),
        )
        month_totals = {
            (row['month'].year, row['month'].month): (row['paid'] or ZERO) - (row['refunds'] or ZERO)
            for row in monthly
        }
        status_counts = dict(Booking.objects.values('status').annotate(count=Count('pk')).values_list('status', 'count'))
        recent = list(Booking.objects.select_related('customer', 'room').order_by('-created_at', '-pk')[:3])
        for booking in recent:
            booking.folio = calculate_booking_folio(booking)

        return render(request, 'admin/admin-dashboard.html', {
            'total_rooms': rooms.count(),
            'maintenance_rooms': rooms.filter(operational_status=Room.OperationalStatus.MAINTENANCE).count(),
            'active_rooms': active_rooms.count(),
            'available_rooms': active_rooms.exclude(pk__in=occupied).count(),
            'total_bookings': Booking.objects.count(),
            'pending_bookings': status_counts.get(Booking.Status.PENDING, 0),
            'total_revenue': paid - refunds,
            'recent_bookings': recent,
            'chart_data': {
                'revenue': {
                    'labels': [date(year, month, 1).strftime('%b') for year, month in months],
                    'values': [float(month_totals.get(month, ZERO)) for month in months],
                },
                'status': {
                    'labels': [label for _, label in Booking.Status.choices],
                    'values': [status_counts.get(status, 0) for status, _ in Booking.Status.choices],
                },
            },
        })


class HomeView(View):
    def get(self, request):
        services = Service.objects.filter(is_available=True)
        rooms = public_rooms()[:3]
        return render(request, "public/index.html", {"services": services, "rooms": rooms})


def custom_403(request, exception=None):
    return render(request, 'errors/403.html', status=403)


def custom_404(request, exception=None):
    return render(request, 'errors/404.html', status=404)
