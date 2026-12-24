from django.contrib import admin
from django.utils.html import format_html

from .models import Room


@admin.register(Room)
class RoomAdmin(admin.ModelAdmin):
    list_display = ('room_number', 'room_type', 'nightly_rate', 'capacity', 'operational_status')
    list_filter = ('operational_status', 'room_type')
    search_fields = ('room_number', 'room_type')
    exclude = ('image_url',)
    readonly_fields = ('current_image',)

    @admin.display(description='Current image')
    def current_image(self, obj):
        url = obj.image.url if obj and obj.image else (obj.image_url if obj else '')
        if not url:
            return 'No image uploaded'
        return format_html('<img src="{}" alt="Current room image" style="max-width:240px; max-height:160px;">', url)

    class Media:
        js = ('rooms/room-image-preview.js',)
