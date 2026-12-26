"""Transactional payment recording and staff verification operations."""

from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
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
def record_cash_receipt(*, booking_id, amount, transaction_type, idempotency_key, reference=''):
    """Record a pending cash receipt against the current booking balance."""
    booking = Booking.objects.select_for_update().get(pk=booking_id)
    if transaction_type not in (PaymentTransaction.TransactionType.ADVANCE, PaymentTransaction.TransactionType.FINAL_BILL):
        raise ValidationError('Choose Advance or Final Bill.')
    if amount <= 0:
        raise ValidationError('Amount must be positive.')
    reference = reference.strip()
    # A reference identifies the same receipt even across separate form submissions.
    key = uuid5(NAMESPACE_URL, 'saltwind:cash-receipt:' + reference.casefold()) if reference else idempotency_key
    existing = PaymentTransaction.objects.filter(idempotency_key=key).first()
    if not existing and reference:
        existing = PaymentTransaction.objects.filter(
            method=PaymentTransaction.Method.CASH, external_reference__iexact=reference,
        ).first()
    if existing:
        if (existing.booking_id != booking.pk or existing.amount != amount
                or existing.transaction_type != transaction_type or existing.method != PaymentTransaction.Method.CASH
                or existing.external_reference.casefold() != reference.casefold()):
            raise ValidationError('This receipt reference or submission has already been used.')
        return existing, False

    folio = calculate_booking_folio(booking)
    pending = PaymentTransaction.objects.filter(
        booking=booking, status=PaymentTransaction.Status.PENDING,
        transaction_type__in=(PaymentTransaction.TransactionType.ADVANCE, PaymentTransaction.TransactionType.FINAL_BILL),
    ).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
    if amount > folio['balance_due'] - pending:
        raise ValidationError('Amount exceeds the balance available after pending payments.')
    try:
        with transaction.atomic():
            entry = record_payment(
                booking=booking, amount=amount, method=PaymentTransaction.Method.CASH,
                transaction_type=transaction_type, idempotency_key=key, external_reference=reference,
            )
    except IntegrityError as exc:
        raise ValidationError('This receipt reference or submission has already been used.') from exc
    return entry, True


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

    if (entry.method == PaymentTransaction.Method.CASH
            and entry.transaction_type != PaymentTransaction.TransactionType.REFUND
            and accepted):
        booking = Booking.objects.select_for_update().get(pk=entry.booking_id)
        if entry.amount > calculate_booking_folio(booking)['balance_due']:
            raise ValidationError('Cash receipt exceeds the current Booking balance due.')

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
