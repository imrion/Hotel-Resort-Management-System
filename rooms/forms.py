from django import forms
from django.db.models.functions import Lower

from .models import Room


class AdminRoomListFilterForm(forms.Form):
    q = forms.CharField(required=False, max_length=100)
    status = forms.ChoiceField(
        required=False,
        choices=[('', 'All statuses'), *Room.OperationalStatus.choices],
    )


class AdminRoomCreateForm(forms.ModelForm):
    class Meta:
        model = Room
        fields = (
            'room_number',
            'room_type',
            'nightly_rate',
            'capacity',
            'operational_status',
            'included_meals',
            'description',
            'image',
        )
        widgets = {
            'room_number': forms.TextInput(attrs={'id': 'room_number'}),
            'room_type': forms.TextInput(attrs={'id': 'room_type'}),
            'nightly_rate': forms.NumberInput(attrs={'id': 'nightly_rate', 'min': '0', 'step': '0.01'}),
            'capacity': forms.NumberInput(attrs={'id': 'capacity', 'min': '1', 'step': '1'}),
            'operational_status': forms.Select(attrs={'id': 'operational_status'}),
            'included_meals': forms.TextInput(attrs={'id': 'included_meals'}),
            'description': forms.Textarea(attrs={'id': 'description'}),
            'image': forms.ClearableFileInput(attrs={'id': 'image', 'accept': 'image/*'}),
        }


class RoomFilterForm(forms.Form):
    check_in = forms.DateField(required=False, input_formats=['%Y-%m-%d'])
    check_out = forms.DateField(required=False, input_formats=['%Y-%m-%d'])
    guests = forms.IntegerField(required=False, min_value=1, max_value=32767)
    room_type = forms.ChoiceField(required=False)
    room_sort = forms.ChoiceField(required=False, choices=[
        ('recommended', 'Recommended'),
        ('price-low', 'Price: low to high'),
        ('price-high', 'Price: high to low'),
        ('capacity', 'Guest capacity'),
    ])
    page = forms.IntegerField(required=False, min_value=1, max_value=2147483647)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        types = Room.objects.filter(
            operational_status=Room.OperationalStatus.ACTIVE,
        ).annotate(type_key=Lower('room_type')).values_list('type_key', flat=True).distinct().order_by('type_key')
        self.fields['room_type'].choices = [('', 'Any type'), *((value, value) for value in types)]

    def clean(self):
        data = super().clean()
        start, end = data.get('check_in'), data.get('check_out')
        if bool(start) != bool(end):
            raise forms.ValidationError('Choose both check-in and check-out dates.')
        if start and end and end <= start:
            self.add_error('check_out', 'Check-out must be after check-in.')
        return data
