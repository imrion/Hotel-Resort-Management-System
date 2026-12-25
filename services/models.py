from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.conf import settings


class Service(models.Model):
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    category = models.CharField(max_length=80, blank=True)
    image = models.ImageField(upload_to='services/', blank=True)
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    is_available = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('name',)
        constraints = [
            models.CheckConstraint(condition=Q(price__gte=0), name='services_price_nonnegative'),
        ]

    def __str__(self):
        return self.name


class ServiceRequest(models.Model):
    """An in-stay guest request; ownership is derived through Stay.booking.customer."""

    class Status(models.TextChoices):
        REQUESTED = 'REQUESTED', 'Requested'
        APPROVED = 'APPROVED', 'Approved'
        IN_PROGRESS = 'IN_PROGRESS', 'In progress'
        COMPLETED = 'COMPLETED', 'Completed'
        REJECTED = 'REJECTED', 'Rejected'
        CANCELLED = 'CANCELLED', 'Cancelled'

    stay = models.ForeignKey(
        'bookings.Stay', on_delete=models.PROTECT, related_name='service_requests',
    )
    service = models.ForeignKey(
        Service, on_delete=models.PROTECT, related_name='guest_requests',
    )
    quantity = models.PositiveIntegerField(default=1)
    unit_price_snapshot = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.REQUESTED)
    guest_note = models.TextField(blank=True)
    staff_note = models.TextField(blank=True)
    processed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='service_requests_processed',
        blank=True,
        null=True,
    )
    processed_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('-created_at',)
        indexes = [models.Index(fields=('stay', 'status'), name='service_req_stay_status_idx')]
        permissions = [
            ('process_service_request', 'Can process an in-stay service request'),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name='service_req_quantity_positive'),
            models.CheckConstraint(condition=Q(unit_price_snapshot__gte=0), name='service_req_price_nonnegative'),
        ]

    def __str__(self):
        return f'{self.service.name} request for stay #{self.stay_id}'
