from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.conf import settings


class Food(models.Model):
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    category = models.CharField(max_length=80, blank=True)
    image = models.ImageField(upload_to='foods/', blank=True)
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
            models.CheckConstraint(condition=Q(price__gte=0), name='foods_price_nonnegative'),
        ]

    def __str__(self):
        return self.name


class FoodOrder(models.Model):
    """An in-stay food request; guest ownership is derived through Stay.booking.customer."""

    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pending'
        ACCEPTED = 'ACCEPTED', 'Accepted'
        PREPARING = 'PREPARING', 'Preparing'
        DELIVERED = 'DELIVERED', 'Delivered'
        REJECTED = 'REJECTED', 'Rejected'
        CANCELLED = 'CANCELLED', 'Cancelled'

    stay = models.ForeignKey(
        'bookings.Stay', on_delete=models.PROTECT, related_name='food_orders',
    )
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    guest_note = models.TextField(blank=True)
    staff_note = models.TextField(blank=True)
    processed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='food_orders_processed',
        blank=True,
        null=True,
    )
    processed_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('-created_at',)
        indexes = [models.Index(fields=('stay', 'status'), name='food_order_stay_status_idx')]
        permissions = [
            ('process_food_order', 'Can process an in-stay food order'),
        ]

    def __str__(self):
        return f'Food order #{self.pk} for stay #{self.stay_id}'


class FoodOrderItem(models.Model):
    order = models.ForeignKey(
        FoodOrder, on_delete=models.PROTECT, related_name='items',
    )
    food = models.ForeignKey(Food, on_delete=models.PROTECT, related_name='order_items')
    quantity = models.PositiveIntegerField()
    unit_price_snapshot = models.DecimalField(max_digits=10, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=('order', 'food'), name='food_order_unique_item'),
            models.CheckConstraint(condition=Q(quantity__gt=0), name='food_order_quantity_positive'),
            models.CheckConstraint(condition=Q(unit_price_snapshot__gte=0), name='food_order_price_nonnegative'),
        ]

    def __str__(self):
        return f'{self.quantity} × {self.food.name}'
