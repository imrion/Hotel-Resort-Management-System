from django import template

from accounts.models import User
from bookings.workflows import guest_checked_in_stays

register = template.Library()


@register.simple_tag
def has_eligible_guest_stay(user):
    return bool(
        user.is_authenticated
        and user.role == User.Role.CUSTOMER
        and guest_checked_in_stays(user).exists()
    )
