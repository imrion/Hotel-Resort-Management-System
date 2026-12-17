from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from foods.models import Food
from rooms.models import Room
from services.models import Service


ACTIVE_CHECKOUT_STATUSES = ('REQUESTED', 'BILL_REVIEWED', 'PAYMENT_VERIFIED', 'ROOM_INSPECTED')


class Booking(models.Model):
    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pending'
        CONFIRMED = 'CONFIRMED', 'Confirmed'
        REJECTED = 'REJECTED', 'Rejected'
        CANCELLED = 'CANCELLED', 'Cancelled'
        COMPLETED = 'COMPLETED', 'Completed'

    class FinancialStatus(models.TextChoices):
        UNPAID = 'UNPAID', 'Unpaid'
        PARTIALLY_PAID = 'PARTIALLY_PAID', 'Partially paid'
        SETTLED = 'SETTLED', 'Settled'
        OUTSTANDING = 'OUTSTANDING', 'Outstanding balance'

    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='bookings',
    )
    room = models.ForeignKey(Room, on_delete=models.PROTECT, related_name='bookings')
    check_in = models.DateField()
    check_out = models.DateField()
    guest_count = models.PositiveSmallIntegerField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    financial_status = models.CharField(
        max_length=16,
        choices=FinancialStatus.choices,
        default=FinancialStatus.UNPAID,
    )
    nightly_rate_snapshot = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('-created_at',)
        indexes = [
            models.Index(fields=('room', 'status', 'check_in', 'check_out'), name='booking_room_dates_idx'),
            models.Index(fields=('customer', 'status'), name='booking_customer_status_idx'),
        ]
        permissions = [
            ('confirm_booking', 'Can confirm a Booking after availability validation'),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(check_out__gt=models.F('check_in')), name='booking_valid_date_range'),
            models.CheckConstraint(condition=Q(guest_count__gt=0), name='booking_guest_count_positive'),
            models.CheckConstraint(condition=Q(nightly_rate_snapshot__gte=0), name='booking_rate_nonnegative'),
        ]

    def clean(self):
        errors = {}
        if self.check_in and self.check_out and self.check_out <= self.check_in:
            errors['check_out'] = 'Check-out must be after check-in.'
        if self.room_id and self.guest_count and self.guest_count > self.room.capacity:
            errors['guest_count'] = 'Guest count cannot exceed room capacity.'
        if errors:
            raise ValidationError(errors)

    @property
    def reserved_nights(self):
        return (self.check_out - self.check_in).days

    def __str__(self):
        return f'Booking #{self.pk} - {self.customer}'


class Stay(models.Model):
    class Status(models.TextChoices):
        NOT_ARRIVED = 'NOT_ARRIVED', 'Not arrived'
        CHECKED_IN = 'CHECKED_IN', 'Checked in'
        CHECKED_OUT = 'CHECKED_OUT', 'Checked out'

    booking = models.ForeignKey(Booking, on_delete=models.PROTECT, related_name='stays')
    segment_start_date = models.DateField()
    segment_end_date = models.DateField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.NOT_ARRIVED)
    actual_check_in_at = models.DateTimeField(null=True, blank=True)
    checked_in_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='stays_checked_in',
        null=True,
        blank=True,
    )
    identity_verified_at = models.DateTimeField(null=True, blank=True)
    identity_verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='stays_identity_verified',
        null=True,
        blank=True,
    )
    identity_verification_method = models.CharField(max_length=50, blank=True)
    actual_check_out_at = models.DateTimeField(null=True, blank=True)
    checked_out_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='stays_checked_out',
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('segment_start_date', 'created_at')
        indexes = [models.Index(fields=('booking', 'status'), name='stay_booking_status_idx')]
        permissions = [
            ('check_in_stay', 'Can physically check guests into a Stay'),
            ('check_out_stay', 'Can check guests out of a Stay'),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(segment_end_date__gt=models.F('segment_start_date')),
                name='stay_valid_segment_range',
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        status='NOT_ARRIVED',
                        actual_check_in_at__isnull=True,
                        actual_check_out_at__isnull=True,
                        checked_in_by__isnull=True,
                        checked_out_by__isnull=True,
                        identity_verified_at__isnull=True,
                        identity_verified_by__isnull=True,
                    )
                    | Q(
                        status='CHECKED_IN',
                        actual_check_in_at__isnull=False,
                        actual_check_out_at__isnull=True,
                        checked_in_by__isnull=False,
                        identity_verified_at__isnull=False,
                        identity_verified_by__isnull=False,
                    )
                    | Q(
                        status='CHECKED_OUT',
                        actual_check_in_at__isnull=False,
                        actual_check_out_at__isnull=False,
                        checked_in_by__isnull=False,
                        checked_out_by__isnull=False,
                        identity_verified_at__isnull=False,
                        identity_verified_by__isnull=False,
                    )
                ),
                name='stay_status_timestamps_consistent',
            ),
            models.CheckConstraint(
                condition=(
                    Q(actual_check_out_at__isnull=True)
                    | Q(actual_check_in_at__lt=models.F('actual_check_out_at'))
                ),
                name='stay_actual_checkout_after_checkin',
            ),
            models.UniqueConstraint(
                fields=('booking',),
                condition=Q(status='CHECKED_IN'),
                name='stay_one_checked_in_per_booking',
            ),
        ]

    def clean(self):
        if not self.booking_id or not self.segment_start_date or not self.segment_end_date:
            return
        if self.segment_start_date < self.booking.check_in or self.segment_end_date > self.booking.check_out:
            raise ValidationError('Stay episode dates must fall within the Booking date range.')
        overlapping = Stay.objects.filter(
            booking_id=self.booking_id,
            segment_start_date__lt=self.segment_end_date,
            segment_end_date__gt=self.segment_start_date,
        )
        if self.pk:
            overlapping = overlapping.exclude(pk=self.pk)
        if overlapping.exists():
            raise ValidationError('Stay episode date ranges cannot overlap.')

    def __str__(self):
        return f'Stay #{self.pk} for booking #{self.booking_id}'


class BookingFood(models.Model):
    booking = models.ForeignKey(Booking, on_delete=models.PROTECT, related_name='food_selections')
    food = models.ForeignKey(Food, on_delete=models.PROTECT, related_name='booking_selections')
    quantity = models.PositiveIntegerField()
    unit_price_snapshot = models.DecimalField(max_digits=10, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=('booking', 'food'), name='booking_food_unique_item'),
            models.CheckConstraint(condition=Q(quantity__gt=0), name='booking_food_quantity_positive'),
            models.CheckConstraint(condition=Q(unit_price_snapshot__gte=0), name='booking_food_price_nonnegative'),
        ]

    def __str__(self):
        return f'{self.food} × {self.quantity}'


class BookingService(models.Model):
    booking = models.ForeignKey(Booking, on_delete=models.PROTECT, related_name='service_selections')
    service = models.ForeignKey(Service, on_delete=models.PROTECT, related_name='booking_selections')
    quantity = models.PositiveIntegerField()
    unit_price_snapshot = models.DecimalField(max_digits=10, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=('booking', 'service'), name='booking_service_unique_item'),
            models.CheckConstraint(condition=Q(quantity__gt=0), name='booking_service_quantity_positive'),
            models.CheckConstraint(condition=Q(unit_price_snapshot__gte=0), name='booking_service_price_nonnegative'),
        ]

    def __str__(self):
        return f'{self.service} × {self.quantity}'


class CheckoutRequest(models.Model):
    class Status(models.TextChoices):
        REQUESTED = 'REQUESTED', 'Requested'
        BILL_REVIEWED = 'BILL_REVIEWED', 'Bill reviewed'
        PAYMENT_VERIFIED = 'PAYMENT_VERIFIED', 'Payment verified'
        ROOM_INSPECTED = 'ROOM_INSPECTED', 'Room inspected'
        COMPLETED = 'COMPLETED', 'Completed'
        REJECTED = 'REJECTED', 'Rejected'
        CANCELLED = 'CANCELLED', 'Cancelled'
        INSPECTION_FAILED = 'INSPECTION_FAILED', 'Inspection failed'

    ACTIVE_STATUSES = (
        Status.REQUESTED,
        Status.BILL_REVIEWED,
        Status.PAYMENT_VERIFIED,
        Status.ROOM_INSPECTED,
    )

    class InspectionResult(models.TextChoices):
        PASSED = 'PASSED', 'Passed'
        FAILED = 'FAILED', 'Failed'

    stay = models.ForeignKey(Stay, on_delete=models.PROTECT, related_name='checkout_requests')
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.REQUESTED)
    requested_at = models.DateTimeField(default=timezone.now)
    reviewed_gross_total_snapshot = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    reviewed_paid_total_snapshot = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    reviewed_balance_due_snapshot = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    bill_reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='checkout_bills_reviewed',
        null=True,
        blank=True,
    )
    bill_reviewed_at = models.DateTimeField(null=True, blank=True)
    payment_reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='checkout_payments_reviewed',
        null=True,
        blank=True,
    )
    payment_reviewed_at = models.DateTimeField(null=True, blank=True)
    inspection_result = models.CharField(max_length=8, choices=InspectionResult.choices, blank=True)
    inspection_notes = models.TextField(blank=True)
    inspected_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='checkout_rooms_inspected',
        null=True,
        blank=True,
    )
    inspected_at = models.DateTimeField(null=True, blank=True)
    closes_booking = models.BooleanField(default=False)
    completed_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='checkout_requests_closed',
        null=True,
        blank=True,
    )
    closed_at = models.DateTimeField(null=True, blank=True)
    resolution_note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('-requested_at',)
        indexes = [models.Index(fields=('stay', 'status'), name='checkout_stay_status_idx')]
        permissions = [
            ('review_checkout_bill', 'Can review a checkout bill'),
            ('verify_checkout_payment', 'Can verify checkout payment'),
            ('inspect_checkout_room', 'Can record checkout room inspection'),
            ('complete_checkout', 'Can complete Stay checkout'),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=('stay',),
                condition=Q(status__in=ACTIVE_CHECKOUT_STATUSES),
                name='checkout_one_active_per_stay',
            ),
            models.CheckConstraint(
                condition=(
                    Q(reviewed_gross_total_snapshot__isnull=True, reviewed_paid_total_snapshot__isnull=True,
                      reviewed_balance_due_snapshot__isnull=True)
                    | Q(reviewed_gross_total_snapshot__gte=0, reviewed_paid_total_snapshot__gte=0,
                       reviewed_balance_due_snapshot__gte=0)
                ),
                name='checkout_review_amounts_nonnegative',
            ),
        ]

    def __str__(self):
        return f'Checkout request #{self.pk} for stay #{self.stay_id}'
