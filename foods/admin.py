from django.contrib import admin

from .models import Food, FoodOrder, FoodOrderItem


@admin.register(Food)
class FoodAdmin(admin.ModelAdmin):
    list_display = ('name', 'category', 'price', 'is_available')
    list_filter = ('category', 'is_available')
    search_fields = ('name', 'category', 'description')


class FoodOrderItemInline(admin.TabularInline):
    model = FoodOrderItem
    extra = 0
    can_delete = False


@admin.register(FoodOrder)
class FoodOrderAdmin(admin.ModelAdmin):
    list_display = ('id', 'stay', 'status', 'created_at', 'processed_by')
    list_filter = ('status', 'created_at')
    search_fields = ('stay__booking__customer__email', 'stay__booking__room__room_number')
    inlines = (FoodOrderItemInline,)
    readonly_fields = ('created_at', 'updated_at')

    def has_delete_permission(self, request, obj=None):
        return False
