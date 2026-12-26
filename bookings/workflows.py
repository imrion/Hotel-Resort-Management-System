"""Authorized, transactional Stay and checkout workflow operations."""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from foods.models import FoodOrder
from payments.billing import calculate_booking_folio, refresh_financial_status
from rooms.models import Room
from services.models import ServiceRequest
from .availability import confirmed_overlaps
from .models import Booking, CheckoutRequest, Stay


def _require_staff_permission(user, permission):
    if not user or not user.is_authenticated or not user.is_active or not user.is_staff:
        raise PermissionDenied('An active staff account is required.')
    if not user.has_perm(permission):
        raise PermissionDenied(f'Missing permission: {permission}.')


def guest_checked_in_stays(user):
    """Return only Stay records that grant this guest access to the Guest Portal."""
    return Stay.objects.filter(
        booking__customer=user,
        booking__status=Booking.Status.CONFIRMED,
        status=Stay.Status.CHECKED_IN,
    ).select_related('booking', 'booking__room')


@transaction.atomic
def confirm_booking(*, booking_id, staff_user):
    """Recheck capacity and half-open date availability at confirmation time."""
    _require_staff_permission(staff_user, 'bookings.confirm_booking')
    booking = Booking.objects.select_related('room').get(pk=booking_id)
    room = Room.objects.select_for_update().get(pk=booking.room_id)
    booking = Booking.objects.select_for_update().get(pk=booking_id)
    if booking.status != Booking.Status.PENDING:
        raise ValidationError('Only a pending Booking can be confirmed.')
    if room.operational_status != Room.OperationalStatus.ACTIVE:
        raise ValidationError('Only an active room can be confirmed for booking.')
    if booking.guest_count > room.capacity:
        raise ValidationError('Guest count exceeds the room capacity.')
    collision = confirmed_overlaps(booking.check_in, booking.check_out).filter(
        room=room,
    ).exclude(pk=booking.pk).exists()
    if collision:
        raise ValidationError('The room is already confirmed for an overlapping date range.')
    booking.status = Booking.Status.CONFIRMED
    booking.save(update_fields=('status', 'updated_at'))
    return booking


@transaction.atomic
def reject_booking(*, booking_id, staff_user):
    """Reject a pending Booking from the superuser Admin Panel."""
    if not staff_user or not staff_user.is_authenticated or not staff_user.is_active or not staff_user.is_superuser:
        raise PermissionDenied('An active superuser account is required.')
    booking = Booking.objects.select_for_update().get(pk=booking_id)
    if booking.status != Booking.Status.PENDING:
        raise ValidationError('Only a pending Booking can be rejected.')
    booking.status = Booking.Status.REJECTED
    booking.save(update_fields=('status', 'updated_at'))
    return booking


@transaction.atomic
def create_stay_episode(*, booking_id, segment_start_date, segment_end_date, staff_user):
    """Create a non-overlapping, half-open Stay episode within its Booking range."""
    _require_staff_permission(staff_user, 'bookings.confirm_booking')
    booking = Booking.objects.select_for_update().get(pk=booking_id)
    if booking.status != Booking.Status.CONFIRMED:
        raise ValidationError('Stay episodes require a confirmed Booking.')
    stay = Stay(
        booking=booking,
        segment_start_date=segment_start_date,
        segment_end_date=segment_end_date,
    )
    stay.full_clean()
    stay.save(force_insert=True)
    return stay


@transaction.atomic
def physically_check_in(*, stay_id, staff_user, identity_verification_method):
    _require_staff_permission(staff_user, 'bookings.check_in_stay')
    stay = Stay.objects.select_for_update().select_related('booking').get(pk=stay_id)
    booking = Booking.objects.select_for_update().get(pk=stay.booking_id)
    if booking.status != Booking.Status.CONFIRMED:
        raise ValidationError('Only a confirmed Booking may be checked in.')
    if stay.status != Stay.Status.NOT_ARRIVED:
        raise ValidationError('Only a not-arrived Stay can be checked in.')
    if not identity_verification_method:
        raise ValidationError({'identity_verification_method': 'Record the identity verification method.'})

    now = timezone.now()
    stay.status = Stay.Status.CHECKED_IN
    stay.actual_check_in_at = now
    stay.checked_in_by = staff_user
    stay.identity_verified_at = now
    stay.identity_verified_by = staff_user
    stay.identity_verification_method = identity_verification_method
    stay.save(update_fields=(
        'status', 'actual_check_in_at', 'checked_in_by', 'identity_verified_at',
        'identity_verified_by', 'identity_verification_method', 'updated_at',
    ))
    return stay


@transaction.atomic
def create_checkout_request(*, stay_id, guest_user):
    stay = Stay.objects.select_for_update().select_related('booking').get(pk=stay_id)
    booking = Booking.objects.select_for_update().get(pk=stay.booking_id)
    if booking.customer_id != guest_user.pk:
        raise PermissionDenied('Guests can request checkout only for their own Stay.')
    if stay.status != Stay.Status.CHECKED_IN:
        raise ValidationError('Checkout can be requested only for an eligible checked-in Stay.')
    return CheckoutRequest.objects.create(stay=stay)


@transaction.atomic
def initiate_staff_checkout(*, stay_id, staff_user):
    _require_staff_permission(staff_user, 'bookings.review_checkout_bill')
    stay = Stay.objects.select_for_update().get(pk=stay_id)
    booking = Booking.objects.select_for_update().get(pk=stay.booking_id)
    if stay.status != Stay.Status.CHECKED_IN or booking.status != Booking.Status.CONFIRMED:
        raise ValidationError('Only a confirmed, checked-in Stay can start checkout.')
    if CheckoutRequest.objects.filter(stay=stay, status__in=CheckoutRequest.ACTIVE_STATUSES).exists():
        raise ValidationError('This Stay already has an active checkout request.')
    return CheckoutRequest.objects.create(stay=stay)


def _unresolved_requests(stay):
    unresolved_food = FoodOrder.objects.filter(
        stay=stay,
        status__in=(FoodOrder.Status.PENDING, FoodOrder.Status.ACCEPTED, FoodOrder.Status.PREPARING),
    ).exists()
    unresolved_service = ServiceRequest.objects.filter(
        stay=stay,
        status__in=(
            ServiceRequest.Status.REQUESTED,
            ServiceRequest.Status.APPROVED,
            ServiceRequest.Status.IN_PROGRESS,
        ),
    ).exists()
    return unresolved_food or unresolved_service


@transaction.atomic
def review_checkout_bill(*, checkout_request_id, staff_user):
    _require_staff_permission(staff_user, 'bookings.review_checkout_bill')
    checkout = CheckoutRequest.objects.select_for_update().select_related('stay__booking').get(
        pk=checkout_request_id,
    )
    booking = Booking.objects.select_for_update().get(pk=checkout.stay.booking_id)
    if checkout.status != CheckoutRequest.Status.REQUESTED:
        raise ValidationError('Only a requested checkout can enter bill review.')
    if _unresolved_requests(checkout.stay):
        raise ValidationError('Resolve or reject all pending Stay requests before bill review.')

    folio = calculate_booking_folio(booking)
    checkout.reviewed_gross_total_snapshot = folio['gross_total']
    checkout.reviewed_paid_total_snapshot = folio['net_paid_total']
    checkout.reviewed_balance_due_snapshot = folio['balance_due']
    checkout.bill_reviewed_by = staff_user
    checkout.bill_reviewed_at = timezone.now()
    checkout.status = CheckoutRequest.Status.BILL_REVIEWED
    checkout.save(update_fields=(
        'reviewed_gross_total_snapshot', 'reviewed_paid_total_snapshot',
        'reviewed_balance_due_snapshot', 'bill_reviewed_by', 'bill_reviewed_at',
        'status', 'updated_at',
    ))
    return checkout


@transaction.atomic
def verify_checkout_payment(*, checkout_request_id, staff_user):
    _require_staff_permission(staff_user, 'bookings.verify_checkout_payment')
    checkout = CheckoutRequest.objects.select_for_update().select_related('stay__booking').get(
        pk=checkout_request_id,
    )
    booking = Booking.objects.select_for_update().get(pk=checkout.stay.booking_id)
    if checkout.status != CheckoutRequest.Status.BILL_REVIEWED:
        raise ValidationError('Bill review must be complete before payment verification.')
    folio = calculate_booking_folio(booking)
    if folio['balance_due'] != 0:
        raise ValidationError('The Booking balance must be settled before checkout payment verification.')

    checkout.status = CheckoutRequest.Status.PAYMENT_VERIFIED
    checkout.payment_reviewed_by = staff_user
    checkout.payment_reviewed_at = timezone.now()
    checkout.save(update_fields=('status', 'payment_reviewed_by', 'payment_reviewed_at', 'updated_at'))
    refresh_financial_status(booking)
    return checkout


@transaction.atomic
def inspect_checkout_room(*, checkout_request_id, staff_user, passed, notes=''):
    _require_staff_permission(staff_user, 'bookings.inspect_checkout_room')
    checkout = CheckoutRequest.objects.select_for_update().select_related('stay').get(
        pk=checkout_request_id,
    )
    if checkout.status != CheckoutRequest.Status.PAYMENT_VERIFIED:
        raise ValidationError('Verified payment is required before room inspection.')
    now = timezone.now()
    checkout.inspection_result = (
        CheckoutRequest.InspectionResult.PASSED if passed
        else CheckoutRequest.InspectionResult.FAILED
    )
    checkout.inspection_notes = notes
    checkout.inspected_by = staff_user
    checkout.inspected_at = now
    checkout.status = (
        CheckoutRequest.Status.ROOM_INSPECTED if passed
        else CheckoutRequest.Status.INSPECTION_FAILED
    )
    checkout.save(update_fields=(
        'inspection_result', 'inspection_notes', 'inspected_by', 'inspected_at',
        'status', 'updated_at',
    ))
    return checkout


@transaction.atomic
def complete_checkout(*, checkout_request_id, staff_user):
    """Complete checkout and Booking closure atomically after server-side validation."""
    _require_staff_permission(staff_user, 'bookings.complete_checkout')
    checkout = CheckoutRequest.objects.select_for_update().select_related('stay__booking').get(
        pk=checkout_request_id,
    )
    stay = Stay.objects.select_for_update().get(pk=checkout.stay_id)
    booking = Booking.objects.select_for_update().get(pk=stay.booking_id)
    if checkout.status != CheckoutRequest.Status.ROOM_INSPECTED:
        raise ValidationError('A passed room inspection is required before checkout completion.')
    if checkout.inspection_result != CheckoutRequest.InspectionResult.PASSED:
        raise ValidationError('The room inspection must pass before checkout completion.')
    if stay.status != Stay.Status.CHECKED_IN:
        raise ValidationError('Only a checked-in Stay can be checked out.')

    # Exclude the current workflow: it is expected to be active until this atomic completion.
    other_active_checkouts = CheckoutRequest.objects.filter(
        stay__booking=booking,
        status__in=CheckoutRequest.ACTIVE_STATUSES,
    ).exclude(pk=checkout.pk).exists()
    if other_active_checkouts:
        raise ValidationError('Resolve other active checkout workflows before completing this Booking.')
    if _unresolved_requests(stay):
        raise ValidationError('Resolve outstanding guest requests before checkout completion.')
    folio = calculate_booking_folio(booking)
    if folio['balance_due'] != 0:
        raise ValidationError('The Booking balance due must be zero before completing checkout.')

    other_active_stays = Stay.objects.filter(
        booking=booking,
        status__in=(Stay.Status.NOT_ARRIVED, Stay.Status.CHECKED_IN),
    ).exclude(pk=stay.pk).exists()
    now = timezone.now()
    stay.status = Stay.Status.CHECKED_OUT
    stay.actual_check_out_at = now
    stay.checked_out_by = staff_user
    stay.save(update_fields=('status', 'actual_check_out_at', 'checked_out_by', 'updated_at'))

    checkout.status = CheckoutRequest.Status.COMPLETED
    checkout.closes_booking = not other_active_stays
    checkout.completed_at = now
    checkout.closed_by = staff_user
    checkout.closed_at = now
    checkout.save(update_fields=(
        'status', 'closes_booking', 'completed_at', 'closed_by', 'closed_at', 'updated_at',
    ))

    if checkout.closes_booking:
        booking.status = Booking.Status.COMPLETED
        booking.save(update_fields=('status', 'updated_at'))
    refresh_financial_status(booking)
    return checkout
