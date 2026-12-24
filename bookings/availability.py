from .models import Booking


def confirmed_overlaps(check_in, check_out):
    """Return confirmed bookings overlapping the half-open date range."""
    return Booking.objects.filter(
        status=Booking.Status.CONFIRMED,
        check_in__lt=check_out,
        check_out__gt=check_in,
    )
