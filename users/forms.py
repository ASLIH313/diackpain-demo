# diackpain/users/forms.py
from django import forms


class LoginForm(forms.Form):
    telephone = forms.CharField(
        max_length=20,
        widget=forms.TextInput(attrs={
            'placeholder': '77 000 00 00',
            'autocomplete': 'tel',
            'inputmode': 'tel',
        }),
        label='Numéro de téléphone'
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={
            'placeholder': '••••••••',
            'autocomplete': 'current-password',
        }),
        label='Mot de passe'
    )

    def clean_telephone(self):
        # Supprimer les espaces du numéro saisi
        tel = self.cleaned_data.get('telephone', '')
        return tel.replace(' ', '').strip()
