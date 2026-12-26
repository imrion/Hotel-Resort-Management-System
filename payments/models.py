import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower


class PaymentTransaction(models.Model):
    """A payment or refund ledger entry for a booking, optionally tied to one Stay."""

    class TransactionType(models.TextChoices):
        ADVANCE = 'ADVANCE', 'Advance payment'
        FINAL_BILL = 'FINAL_BILL', 'Final bill payment'
        REFUND = 'REFUND', 'Refund'

    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pending verification'
        PAID = 'PAID', 'Paid and verified'
        FAILED = 'FAILED', 'Failed'
        REFUNDED = 'REFUNDED', 'Refunded and verified'

    class Method(models.TextChoices):
        CASH = 'CASH', 'Cash'
        CARD = 'CARD', 'Card'
        BANK_TRANSFER = 'BANK_TRANSFER', 'Bank transfer'
        ONLINE = 'ONLINE', 'Online'

    booking = models.ForeignKey(
        'bookings.Booking', on_delete=models.PROTECT, related_name='payment_transactions',
    )
    stay = models.ForeignKey(
        'bookings.Stay', on_delete=models.PROTECT, related_name='payment_transactions',
        null=True, blank=True,
    )
    transaction_type = models.CharField(max_length=12, choices=TransactionType.choices)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
    )
    method = models.CharField(max_length=16, choices=Method.choices)
    idempotency_key = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    cash_submission_key = models.UUIDField(null=True, blank=True, unique=True, editable=False)
    physical_receipt_number = models.CharField(max_length=120, null=True, blank=True)
    external_reference = models.CharField(max_length=120, blank=True)
    refund_of = models.ForeignKey(
        'self', on_delete=models.PROTECT, related_name='refund_transactions', null=True, blank=True,
    )
    submitted_at = models.DateTimeField(auto_now_add=True)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='payment_transactions_verified',
        null=True,
        blank=True,
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    verification_note = models.TextField(blank=True)

    class Meta:
        ordering = ('-submitted_at',)
        indexes = [
            models.Index(fields=('booking', 'status'), name='payment_booking_status_idx'),
            models.Index(fields=('stay', 'status'), name='payment_stay_status_idx'),
        ]
        permissions = [
            ('verify_payment_transaction', 'Can verify payment and refund transactions'),
        ]
        constraints = [
            models.UniqueConstraint(
                Lower('physical_receipt_number'),
                condition=Q(physical_receipt_number__isnull=False),
                name='payment_physical_receipt_unique',
            ),
            models.CheckConstraint(condition=Q(amount__gt=0), name='payment_amount_positive'),
            models.CheckConstraint(
                condition=(
                    Q(transaction_type='REFUND', refund_of__isnull=False)
                    | Q(transaction_type__in=('ADVANCE', 'FINAL_BILL'), refund_of__isnull=True)
                ),
                name='payment_refund_link_consistent',
            ),
            models.CheckConstraint(
                condition=(
                    Q(status='PENDING', verified_by__isnull=True, verified_at__isnull=True)
                    | Q(status__in=('PAID', 'FAILED', 'REFUNDED'), verified_by__isnull=False,
                        verified_at__isnull=False)
                ),
                name='payment_verification_audit_consistent',
            ),
            models.CheckConstraint(
                condition=(
                    Q(transaction_type='REFUND', status__in=('PENDING', 'REFUNDED', 'FAILED'))
                    | Q(transaction_type__in=('ADVANCE', 'FINAL_BILL'), status__in=('PENDING', 'PAID', 'FAILED'))
                ),
                name='payment_type_status_consistent',
            ),
        ]

    def clean(self):
        errors = {}
        if self.physical_receipt_number:
            self.physical_receipt_number = self.physical_receipt_number.strip().upper() or None
        if (self._state.adding and self.method == self.Method.CASH
                and not self.physical_receipt_number):
            errors['physical_receipt_number'] = 'A physical cash receipt number is required.'
        if self.stay_id and self.booking_id and self.stay.booking_id != self.booking_id:
            errors['stay'] = 'The Stay must belong to the selected Booking.'
        if self.transaction_type == self.TransactionType.REFUND:
            if not self.refund_of_id:
                errors['refund_of'] = 'A refund must reference the original payment transaction.'
            elif self.refund_of.transaction_type == self.TransactionType.REFUND:
                errors['refund_of'] = 'A refund must reference a payment, not another refund.'
            elif self.refund_of.booking_id != self.booking_id:
                errors['refund_of'] = 'The refunded transaction must belong to the same Booking.'
        elif self.refund_of_id:
            errors['refund_of'] = 'Only refund transactions may reference an original payment.'
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f'{self.get_transaction_type_display()} #{self.pk} - {self.amount}'
