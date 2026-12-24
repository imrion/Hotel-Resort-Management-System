from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q


class Room(models.Model):
    class OperationalStatus(models.TextChoices):
        ACTIVE = 'ACTIVE', 'Active'
        MAINTENANCE = 'MAINTENANCE', 'Maintenance'
        INACTIVE = 'INACTIVE', 'Inactive'

    room_number = models.CharField(max_length=20, unique=True)
    room_type = models.CharField(max_length=80)
    nightly_rate = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    capacity = models.PositiveSmallIntegerField()
    operational_status = models.CharField(
        max_length=16,
        choices=OperationalStatus.choices,
        default=OperationalStatus.ACTIVE,
    )
    included_meals = models.CharField(max_length=255, blank=True)
    description = models.TextField(blank=True)
    image_url = models.URLField(blank=True)
    image = models.ImageField(upload_to='rooms/', blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('room_number',)
        constraints = [
            models.CheckConstraint(condition=Q(nightly_rate__gte=0), name='rooms_nightly_rate_nonnegative'),
            models.CheckConstraint(condition=Q(capacity__gt=0), name='rooms_capacity_positive'),
        ]

    def __str__(self):
        return f'{self.room_number} - {self.room_type}'
