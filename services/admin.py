from django.contrib import admin

from .models import Service, ServiceRequest


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = ('name', 'category', 'price', 'is_available')
    list_filter = ('category', 'is_available')
    search_fields = ('name', 'category', 'description')


@admin.register(ServiceRequest)
class ServiceRequestAdmin(admin.ModelAdmin):
    list_display = ('id', 'stay', 'service', 'quantity', 'status', 'created_at', 'processed_by')
    list_filter = ('status', 'created_at')
    search_fields = (
        'service__name', 'stay__booking__customer__email',
        'stay__booking__room__room_number',
    )
    readonly_fields = ('created_at', 'updated_at')

    def has_delete_permission(self, request, obj=None):
        return False
