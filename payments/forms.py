from django import forms

from bookings.models import Booking


class AdminBillFilterForm(forms.Form):
    q = forms.CharField(required=False, max_length=100)
    status = forms.ChoiceField(
        required=False,
        choices=(('', 'All'), *Booking.FinancialStatus.choices),
    )


class AdminPaymentVerificationForm(forms.Form):
    accepted = forms.ChoiceField(choices=(('yes', 'Accept'), ('no', 'Fail')))
    note = forms.CharField(required=False, max_length=500)
