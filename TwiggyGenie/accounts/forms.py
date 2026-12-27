from decimal import Decimal

from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.db import transaction

from .constants import CITY_CHOICES, DIET_CHOICES, VALID_ALLERGENS, normalize_allergens
from .models import User, UserProfile

ALLERGEN_CHOICES = [(a, a.replace('_', ' ').title()) for a in sorted(VALID_ALLERGENS)]


class SignupForm(UserCreationForm):
    email = forms.EmailField(required=True)
    city = forms.ChoiceField(choices=CITY_CHOICES, initial='Bengaluru')
    diet = forms.ChoiceField(choices=DIET_CHOICES, initial='veg')
    default_budget = forms.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0.01'),
        initial=Decimal('500.00'),
    )

    class Meta:
        model = User
        fields = ('username', 'email', 'first_name', 'last_name')

    def clean_email(self) -> str:
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('A user with this email already exists.')
        return email

    def save(self, commit: bool = True) -> User:
        with transaction.atomic():
            user = super().save(commit=False)
            user.email = self.cleaned_data['email']
            if commit:
                user.save()
                UserProfile.objects.create(
                    user=user,
                    city=self.cleaned_data['city'],
                    diet=self.cleaned_data['diet'],
                    default_budget=self.cleaned_data['default_budget'],
                )
        return user


class LoginForm(AuthenticationForm):
    username = forms.CharField(
        label='Username',
        widget=forms.TextInput(attrs={'autofocus': True, 'placeholder': 'Enter your username'}),
    )


class UserProfileForm(forms.ModelForm):
    allergens = forms.MultipleChoiceField(
        choices=ALLERGEN_CHOICES,
        required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text='Select any allergens to strictly avoid.',
    )

    class Meta:
        model = UserProfile
        fields = (
            'phone_number',
            'address',
            'city',
            'diet',
            'allergens',
            'default_budget',
            'latitude',
            'longitude',
        )
        widgets = {
            'address': forms.Textarea(attrs={'rows': 3}),
        }

    def clean_allergens(self) -> list[str]:
        raw = self.cleaned_data.get('allergens', [])
        try:
            return normalize_allergens(list(raw))
        except ValueError as exc:
            raise forms.ValidationError(str(exc)) from exc
