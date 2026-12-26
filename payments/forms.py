from decimal import Decimal

from django import forms

from bookings.models import Booking
from .models import PaymentTransaction


class AdminBillFilterForm(forms.Form):
    q = forms.CharField(required=False, max_length=100)
    status = forms.ChoiceField(
        required=False,
        choices=(('', 'All'), *Booking.FinancialStatus.choices),
    )


class AdminPaymentVerificationForm(forms.Form):
    accepted = forms.ChoiceField(choices=(('yes', 'Accept'), ('no', 'Fail')))
    note = forms.CharField(required=False, max_length=500)


class CashReceiptForm(forms.Form):
    booking = forms.ModelChoiceField(queryset=Booking.objects.all())
    amount = forms.DecimalField(min_value=Decimal('0.01'), max_digits=12, decimal_places=2)
    transaction_type = forms.ChoiceField(choices=(
        (PaymentTransaction.TransactionType.ADVANCE, 'Advance'),
        (PaymentTransaction.TransactionType.FINAL_BILL, 'Final Bill'),
    ))
    reference = forms.CharField(required=False, max_length=120)
    physical_receipt_number = forms.CharField(max_length=120)
    idempotency_key = forms.UUIDField(widget=forms.HiddenInput)
