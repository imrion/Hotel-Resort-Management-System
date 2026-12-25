from django import forms

from bookings.availability import confirmed_overlaps
from rooms.models import Room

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


class BookingRequestForm(forms.ModelForm):
    guest_count = forms.IntegerField(
        min_value=1,
        widget=forms.NumberInput(attrs={'id': 'guests', 'min': '1', 'step': '1'}),
    )

    class Meta:
        model = Booking
        fields = ('room', 'check_in', 'check_out', 'guest_count')
        widgets = {
            'room': forms.Select(attrs={'id': 'room'}),
            'check_in': forms.DateInput(attrs={'id': 'check_in', 'type': 'date'}),
            'check_out': forms.DateInput(attrs={'id': 'check_out', 'type': 'date'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['room'].queryset = Room.objects.filter(
            operational_status=Room.OperationalStatus.ACTIVE,
        ).order_by('room_number')
        self.fields['room'].label_from_instance = lambda room: (
            f'Room {room.room_number} · {room.room_type} · '
            f'BDT {room.nightly_rate}/night · sleeps {room.capacity}'
        )

    def clean(self):
        cleaned_data = super().clean()
        room = cleaned_data.get('room')
        check_in = cleaned_data.get('check_in')
        check_out = cleaned_data.get('check_out')

        if room and check_in and check_out and check_out > check_in:
            if confirmed_overlaps(check_in, check_out).filter(room=room).exists():
                self.add_error('room', 'This room is already confirmed for an overlapping date range.')
        return cleaned_data


class CustomerBookingListFilterForm(forms.Form):
    q = forms.CharField(required=False, max_length=100, strip=True)
    status = forms.ChoiceField(
        required=False,
        choices=(('', 'All statuses'), *Booking.Status.choices),
    )
