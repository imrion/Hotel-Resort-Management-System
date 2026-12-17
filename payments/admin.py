from django.contrib import admin

from .models import PaymentTransaction


@admin.register(PaymentTransaction)
class PaymentTransactionAdmin(admin.ModelAdmin):
    list_display = (
        'id', 'booking', 'stay', 'transaction_type', 'amount', 'method', 'status',
        'submitted_at', 'verified_by',
    )
    list_filter = ('transaction_type', 'status', 'method', 'submitted_at')
    search_fields = ('booking__customer__email', 'external_reference', 'idempotency_key')
    readonly_fields = ('idempotency_key', 'submitted_at', 'verified_at')

    def has_delete_permission(self, request, obj=None):
        return False
