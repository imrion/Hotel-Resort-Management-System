from django.contrib import admin

from .models import Booking, BookingFood, BookingService, CheckoutRequest, Stay


class HistoricalModelAdmin(admin.ModelAdmin):
    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Booking)
class BookingAdmin(HistoricalModelAdmin):
    list_display = ('id', 'customer', 'room', 'check_in', 'check_out', 'status', 'guest_count')
    list_filter = ('status', 'check_in', 'check_out')
    search_fields = ('customer__email', 'room__room_number')


@admin.register(Stay)
class StayAdmin(HistoricalModelAdmin):
    list_display = ('id', 'booking', 'segment_start_date', 'segment_end_date', 'status')
    list_filter = ('status', 'segment_start_date')
    search_fields = ('booking__customer__email', 'booking__room__room_number')


@admin.register(BookingFood)
class BookingFoodAdmin(HistoricalModelAdmin):
    list_display = ('booking', 'food', 'quantity', 'unit_price_snapshot')


@admin.register(BookingService)
class BookingServiceAdmin(HistoricalModelAdmin):
    list_display = ('booking', 'service', 'quantity', 'unit_price_snapshot')


@admin.register(CheckoutRequest)
class CheckoutRequestAdmin(HistoricalModelAdmin):
    list_display = ('id', 'stay', 'status', 'requested_at', 'closes_booking')
    list_filter = ('status', 'requested_at', 'closes_booking')
