"""Guest food ordering and authorized staff processing operations."""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from bookings.models import Booking, CheckoutRequest, Stay
from .models import Food, FoodOrder, FoodOrderItem


FOOD_ORDER_STATUS_TRANSITIONS = {
    FoodOrder.Status.PENDING: frozenset((
        FoodOrder.Status.ACCEPTED,
        FoodOrder.Status.REJECTED,
        FoodOrder.Status.CANCELLED,
    )),
    FoodOrder.Status.ACCEPTED: frozenset((
        FoodOrder.Status.PREPARING,
        FoodOrder.Status.CANCELLED,
    )),
    FoodOrder.Status.PREPARING: frozenset((FoodOrder.Status.DELIVERED,)),
}


def available_food_order_transitions(current_status):
    """Return the workflow's allowed next statuses for display in staff UI."""
    return FOOD_ORDER_STATUS_TRANSITIONS.get(current_status, frozenset())


def _require_staff_permission(user):
    if not user or not user.is_authenticated or not user.is_active or not user.is_staff:
        raise PermissionDenied('An active staff account is required.')
    if not user.has_perm('foods.process_food_order'):
        raise PermissionDenied('Missing permission: foods.process_food_order.')


@transaction.atomic
def submit_food_order(*, stay_id, guest_user, items, guest_note=''):
    stay = Stay.objects.select_related('booking').get(pk=stay_id)
    booking = Booking.objects.select_for_update().get(pk=stay.booking_id)
    stay = Stay.objects.select_for_update().get(pk=stay.pk)
    if booking.customer_id != guest_user.pk:
        raise PermissionDenied('Guests can order food only for their own Stay.')
    if stay.status != Stay.Status.CHECKED_IN or booking.status != Booking.Status.CONFIRMED:
        raise ValidationError('Food orders require an eligible checked-in Stay.')
    if CheckoutRequest.objects.filter(
        stay=stay, status__in=CheckoutRequest.ACTIVE_STATUSES,
    ).exists():
        raise ValidationError('Food orders are paused while a checkout request is active.')
    if not items:
        raise ValidationError('A food order must contain at least one item.')

    order = FoodOrder.objects.create(stay=stay, guest_note=guest_note)
    seen = set()
    for food_id, quantity in items.items():
        if food_id in seen:
            raise ValidationError('Each food item may appear only once in an order.')
        seen.add(food_id)
        food = Food.objects.get(pk=food_id, is_available=True)
        FoodOrderItem.objects.create(
            order=order,
            food=food,
            quantity=quantity,
            unit_price_snapshot=food.price,
        )
    return order


@transaction.atomic
def process_food_order(*, order_id, staff_user, new_status, note=''):
    _require_staff_permission(staff_user)
    order = FoodOrder.objects.select_for_update().select_related('stay__booking').get(pk=order_id)
    booking = Booking.objects.select_for_update().get(pk=order.stay.booking_id)
    if CheckoutRequest.objects.filter(
        stay=order.stay,
        status__in=(
            CheckoutRequest.Status.BILL_REVIEWED,
            CheckoutRequest.Status.PAYMENT_VERIFIED,
            CheckoutRequest.Status.ROOM_INSPECTED,
        ),
    ).exists():
        raise ValidationError('The reviewed Booking folio is frozen until checkout is terminal.')

    if new_status not in available_food_order_transitions(order.status):
        raise ValidationError(f'Invalid food order transition: {order.status} to {new_status}.')
    order.status = new_status
    order.staff_note = note
    order.processed_by = staff_user
    order.processed_at = timezone.now()
    order.save(update_fields=('status', 'staff_note', 'processed_by', 'processed_at', 'updated_at'))
    return order
