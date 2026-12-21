"""Transactional payment recording and staff verification operations."""

from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from bookings.models import Booking
from .billing import calculate_booking_folio, refresh_financial_status
from .models import PaymentTransaction


def _require_staff_permission(user, permission):
    if not user or not user.is_authenticated or not user.is_active or not user.is_staff:
        raise PermissionDenied('An active staff account is required.')
    if not user.has_perm(permission):
        raise PermissionDenied(f'Missing permission: {permission}.')


def record_payment(*, booking, amount, method, transaction_type, idempotency_key,
                   stay=None, external_reference=''):
    """Create a pending payment entry; it is not credited until staff verifies it."""
    entry = PaymentTransaction(
        booking=booking,
        stay=stay,
        transaction_type=transaction_type,
        amount=amount,
        method=method,
        idempotency_key=idempotency_key,
        external_reference=external_reference,
    )
    entry.full_clean()
    entry.save(force_insert=True)
    return entry


@transaction.atomic
def record_refund(*, original_transaction, amount, method, idempotency_key,
                  external_reference='', stay=None):
    """Create a pending refund up to the captured payment amount."""
    original = PaymentTransaction.objects.select_for_update().get(pk=original_transaction.pk)
    if original.transaction_type == PaymentTransaction.TransactionType.REFUND:
        raise ValidationError('A refund must reference an advance or final payment.')
    if original.status != PaymentTransaction.Status.PAID:
        raise ValidationError('Only a staff-verified payment can be refunded.')
    already_refunded = original.refund_transactions.exclude(
        status=PaymentTransaction.Status.FAILED,
    ).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
    if already_refunded + Decimal(amount) > original.amount:
        raise ValidationError('Refund total cannot exceed the original payment amount.')

    entry = PaymentTransaction(
        booking=original.booking,
        stay=stay,
        transaction_type=PaymentTransaction.TransactionType.REFUND,
        amount=amount,
        method=method,
        idempotency_key=idempotency_key,
        external_reference=external_reference,
        refund_of=original,
    )
    entry.full_clean()
    entry.save(force_insert=True)
    return entry


@transaction.atomic
def verify_payment_transaction(*, transaction_id, staff_user, accepted, note=''):
    """Staff verifies a pending payment or refund; only accepted funds affect billing."""
    _require_staff_permission(staff_user, 'payments.verify_payment_transaction')
    entry = PaymentTransaction.objects.select_for_update().select_related('booking').get(pk=transaction_id)
    if entry.status != PaymentTransaction.Status.PENDING:
        raise ValidationError('Only pending transactions can be verified.')

    if entry.transaction_type == PaymentTransaction.TransactionType.REFUND:
        if accepted:
            original = PaymentTransaction.objects.select_for_update().get(pk=entry.refund_of_id)
            if original.status != PaymentTransaction.Status.PAID:
                raise ValidationError('The original payment is no longer refundable.')
            prior_refunds = original.refund_transactions.exclude(pk=entry.pk).exclude(
                status=PaymentTransaction.Status.FAILED,
            ).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
            if prior_refunds + entry.amount > original.amount:
                raise ValidationError('Refund total cannot exceed the original payment amount.')
            entry.status = PaymentTransaction.Status.REFUNDED
        else:
            entry.status = PaymentTransaction.Status.FAILED
    else:
        entry.status = PaymentTransaction.Status.PAID if accepted else PaymentTransaction.Status.FAILED

    entry.verified_by = staff_user
    entry.verified_at = timezone.now()
    entry.verification_note = note
    entry.save(update_fields=('status', 'verified_by', 'verified_at', 'verification_note'))
    folio = refresh_financial_status(entry.booking)
    return entry, folio
