from django.contrib import admin

from .models import Room


@admin.register(Room)
class RoomAdmin(admin.ModelAdmin):
    list_display = ('room_number', 'room_type', 'nightly_rate', 'capacity', 'operational_status')
    list_filter = ('operational_status', 'room_type')
    search_fields = ('room_number', 'room_type')
