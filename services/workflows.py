"""Guest service requests and authorized staff processing operations."""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from bookings.models import Booking, CheckoutRequest, Stay
from .models import Service, ServiceRequest


SERVICE_REQUEST_TRANSITIONS = {
    ServiceRequest.Status.REQUESTED: frozenset((ServiceRequest.Status.APPROVED, ServiceRequest.Status.REJECTED)),
    ServiceRequest.Status.APPROVED: frozenset((ServiceRequest.Status.IN_PROGRESS, ServiceRequest.Status.COMPLETED)),
    ServiceRequest.Status.IN_PROGRESS: frozenset((ServiceRequest.Status.COMPLETED,)),
}


def available_service_request_transitions(current_status):
    return SERVICE_REQUEST_TRANSITIONS.get(current_status, frozenset())


def _require_staff_permission(user):
    if not user or not user.is_authenticated or not user.is_active or not user.is_staff:
        raise PermissionDenied('An active staff account is required.')
    if not user.has_perm('services.process_service_request'):
        raise PermissionDenied('Missing permission: services.process_service_request.')


@transaction.atomic
def submit_service_request(*, stay_id, guest_user, service_id, quantity=1, guest_note=''):
    stay = Stay.objects.select_related('booking').get(pk=stay_id)
    booking = Booking.objects.select_for_update().get(pk=stay.booking_id)
    stay = Stay.objects.select_for_update().get(pk=stay.pk)
    if booking.customer_id != guest_user.pk:
        raise PermissionDenied('Guests can request services only for their own Stay.')
    if stay.status != Stay.Status.CHECKED_IN or booking.status != Booking.Status.CONFIRMED:
        raise ValidationError('Service requests require an eligible checked-in Stay.')
    if CheckoutRequest.objects.filter(
        stay=stay, status__in=CheckoutRequest.ACTIVE_STATUSES,
    ).exists():
        raise ValidationError('Service requests are paused while a checkout request is active.')
    if quantity <= 0:
        raise ValidationError({'quantity': 'Quantity must be positive.'})
    service = Service.objects.get(pk=service_id, is_available=True)
    request = ServiceRequest.objects.create(
        stay=stay,
        service=service,
        quantity=quantity,
        unit_price_snapshot=service.price,
        guest_note=guest_note,
    )
    return request


@transaction.atomic
def process_service_request(*, request_id, staff_user, new_status, note=''):
    _require_staff_permission(staff_user)
    request = ServiceRequest.objects.select_for_update().select_related('stay__booking').get(pk=request_id)
    booking = Booking.objects.select_for_update().get(pk=request.stay.booking_id)
    if CheckoutRequest.objects.filter(
        stay=request.stay,
        status__in=(
            CheckoutRequest.Status.BILL_REVIEWED,
            CheckoutRequest.Status.PAYMENT_VERIFIED,
            CheckoutRequest.Status.ROOM_INSPECTED,
        ),
    ).exists():
        raise ValidationError('The reviewed Booking folio is frozen until checkout is terminal.')

    if new_status not in available_service_request_transitions(request.status):
        raise ValidationError(f'Invalid service request transition: {request.status} to {new_status}.')
    request.status = new_status
    request.staff_note = note
    request.processed_by = staff_user
    request.processed_at = timezone.now()
    request.save(update_fields=('status', 'staff_note', 'processed_by', 'processed_at', 'updated_at'))
    return request
