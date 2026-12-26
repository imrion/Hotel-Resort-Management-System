from bookings.models import Booking


def admin_notification_counts(request):
    """Counts shared by the custom Admin header."""
    match = getattr(request, 'resolver_match', None)
    if not (request.user.is_authenticated and request.user.is_superuser and match
            and (match.url_name or '').startswith('admin_')):
        return {}
    pending = Booking.objects.filter(status=Booking.Status.PENDING).count()
    unpaid = Booking.objects.filter(
        status=Booking.Status.CONFIRMED,
        financial_status__in=(Booking.FinancialStatus.UNPAID, Booking.FinancialStatus.PARTIALLY_PAID,
                              Booking.FinancialStatus.OUTSTANDING),
    ).count()
    return {'admin_pending_bookings': pending, 'admin_unpaid_bookings': unpaid,
            'admin_notification_count': pending + unpaid}
