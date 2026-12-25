from django import forms

from .models import Service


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


class AdminServiceForm(forms.ModelForm):
    class Meta:
        model = Service
        fields = ('name', 'category', 'description', 'price', 'is_available', 'image')
        widgets = {
            'name': forms.TextInput(attrs={'id': 'name'}),
            'category': forms.TextInput(attrs={'id': 'category'}),
            'description': forms.Textarea(attrs={'id': 'description', 'rows': 4}),
            'price': forms.NumberInput(attrs={'id': 'price', 'min': '0', 'step': '0.01'}),
            'is_available': forms.CheckboxInput(attrs={'id': 'is_available'}),
            'image': forms.ClearableFileInput(attrs={'id': 'image', 'accept': 'image/*'}),
        }
