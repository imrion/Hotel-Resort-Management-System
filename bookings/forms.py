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


class AdminStayCheckInForm(forms.Form):
    stay_id = forms.IntegerField(required=False, min_value=1, widget=forms.HiddenInput)
    guest_name = forms.CharField(max_length=150, label='Arriving guest name')
    guest_phone = forms.CharField(max_length=30, label='Guest phone')
    identity_verification_method = forms.CharField(max_length=50, label='Identity verification method')
    identity_confirmed = forms.BooleanField(label='I verified the guest identity')
    booking_confirmed = forms.BooleanField(label='I verified the Booking details')


class AdminCheckoutInspectionForm(forms.Form):
    result = forms.ChoiceField(choices=(('PASSED', 'Passed'), ('FAILED', 'Failed')))
    notes = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 2}))
