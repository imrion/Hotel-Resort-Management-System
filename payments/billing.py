"""Single source of truth for booking folios and financial settlement state."""

from decimal import Decimal

from django.db.models import Sum

from bookings.models import Booking
from foods.models import FoodOrder, FoodOrderItem
from payments.models import PaymentTransaction
from services.models import ServiceRequest


ZERO = Decimal('0.00')


def _line_total(items):
    total = ZERO
    for item in items:
        total += item.unit_price_snapshot * item.quantity
    return total


def calculate_booking_folio(booking):
    """Calculate charges and verified funds; pending/failed transactions are excluded."""
    booking_id = booking.pk if isinstance(booking, Booking) else booking
    # Reload to use database-normalized Decimal fields even when callers pass an
    # instance created with string-valued Decimal inputs.
    booking = Booking.objects.get(pk=booking_id)

    room_charge = booking.nightly_rate_snapshot * booking.reserved_nights
    booking_food = _line_total(booking.food_selections.all())
    booking_services = _line_total(booking.service_selections.all())

    food_order_items = FoodOrderItem.objects.filter(
        order__stay__booking=booking,
        order__status=FoodOrder.Status.DELIVERED,
    )
    stay_food = _line_total(food_order_items)
    completed_service_requests = ServiceRequest.objects.filter(
        stay__booking=booking,
        status=ServiceRequest.Status.COMPLETED,
    )
    stay_services = _line_total(completed_service_requests)

    gross_total = room_charge + booking_food + booking_services + stay_food + stay_services
    paid_transactions = PaymentTransaction.objects.filter(
        booking=booking,
        status=PaymentTransaction.Status.PAID,
        transaction_type__in=(
            PaymentTransaction.TransactionType.ADVANCE,
            PaymentTransaction.TransactionType.FINAL_BILL,
        ),
    )
    verified_payments = paid_transactions.aggregate(total=Sum('amount'))['total'] or ZERO
    verified_refunds = PaymentTransaction.objects.filter(
        booking=booking,
        transaction_type=PaymentTransaction.TransactionType.REFUND,
        status=PaymentTransaction.Status.REFUNDED,
    ).aggregate(total=Sum('amount'))['total'] or ZERO
    net_paid_total = verified_payments - verified_refunds
    balance_due = max(gross_total - net_paid_total, ZERO)
    credit_balance = max(net_paid_total - gross_total, ZERO)

    return {
        'room_charge': room_charge,
        'booking_food': booking_food,
        'booking_services': booking_services,
        'stay_food': stay_food,
        'stay_services': stay_services,
        'gross_total': gross_total,
        'verified_payments': verified_payments,
        'verified_refunds': verified_refunds,
        'net_paid_total': net_paid_total,
        'balance_due': balance_due,
        'credit_balance': credit_balance,
    }


def refresh_financial_status(booking):
    """Update settlement status without changing the Booking's operational status."""
    folio = calculate_booking_folio(booking)
    if folio['balance_due'] == ZERO:
        status = Booking.FinancialStatus.SETTLED
    elif booking.status == Booking.Status.COMPLETED:
        status = Booking.FinancialStatus.OUTSTANDING
    elif folio['net_paid_total'] > ZERO:
        status = Booking.FinancialStatus.PARTIALLY_PAID
    else:
        status = Booking.FinancialStatus.UNPAID

    if booking.financial_status != status:
        booking.financial_status = status
        booking.save(update_fields=('financial_status', 'updated_at'))
    return folio
