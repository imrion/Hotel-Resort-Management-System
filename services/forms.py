from django import forms


class AdminServiceListFilterForm(forms.Form):
    q = forms.CharField(required=False, max_length=100)
    availability = forms.ChoiceField(
        required=False,
        choices=(
            ('', 'All availability'),
            ('available', 'Available'),
            ('unavailable', 'Unavailable'),
        ),
    )
