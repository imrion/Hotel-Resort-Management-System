from django import forms

from .models import Booking, Stay


class AdminBookingListFilterForm(forms.Form):
    q = forms.CharField(required=False, max_length=100)
    status = forms.ChoiceField(
        required=False,
        choices=(('', 'All booking statuses'), *Booking.Status.choices),
    )
    stay_status = forms.ChoiceField(
        required=False,
        choices=(('', 'All stay statuses'), *Stay.Status.choices),
    )
