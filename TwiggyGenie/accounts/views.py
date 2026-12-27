import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from .constants import DEFAULT_CITY_COORDS
from .forms import LoginForm, SignupForm, UserProfileForm
from .models import User, UserProfile
from .serializers import EvalTokenSerializer, RegisterSerializer, UserProfileSerializer


# ---------------------------------------------------------------------------
# Session-based HTML Views
# ---------------------------------------------------------------------------

def signup_view(request):
    if request.user.is_authenticated:
        return redirect('profile')
    if request.method == 'POST':
        form = SignupForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, 'Account created successfully! Welcome to Twiggy Genie.')
            return redirect('profile')
    else:
        form = SignupForm()
    return render(request, 'accounts/signup.html', {'form': form})


def login_view(request):
    if request.user.is_authenticated:
        return redirect('profile')
    if request.method == 'POST':
        form = LoginForm(request, data=request.POST)
        if form.is_valid():
            login(request, form.get_user())
            messages.success(request, 'Logged in successfully.')
            next_url = request.GET.get('next') or request.POST.get('next')
            if next_url and url_has_allowed_host_and_scheme(
                next_url,
                allowed_hosts={request.get_host()},
                require_https=request.is_secure(),
            ):
                return redirect(next_url)
            return redirect('profile')
    else:
        form = LoginForm(request)
    return render(request, 'accounts/login.html', {'form': form})


@require_POST
def logout_view(request):
    logout(request)
    messages.info(request, 'You have been logged out.')
    return redirect('home')


@login_required
def profile_view(request):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    return render(request, 'accounts/profile.html', {'profile': profile})


@login_required
def profile_edit_view(request):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    if request.method == 'POST':
        form = UserProfileForm(request.POST, instance=profile)
        if form.is_valid():
            form.save()
            messages.success(request, 'Profile updated successfully.')
            return redirect('profile')
    else:
        form = UserProfileForm(instance=profile)
    return render(request, 'accounts/profile_edit.html', {'form': form})


# ---------------------------------------------------------------------------
# DRF + SimpleJWT API Views
# ---------------------------------------------------------------------------

class RegisterAPIView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        refresh = RefreshToken.for_user(user)
        return Response(
            {
                'user': {
                    'id': user.id,
                    'username': user.username,
                    'email': user.email,
                },
                'profile': UserProfileSerializer(user.profile).data,
                'access': str(refresh.access_token),
                'refresh': str(refresh),
            },
            status=status.HTTP_201_CREATED,
        )


class ProfileAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        return Response(UserProfileSerializer(profile).data)

    def patch(self, request):
        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        serializer = UserProfileSerializer(profile, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class EvalTokenThrottle(AnonRateThrottle):
    rate = '120/hour'


class EvalTokenAPIView(APIView):
    """
    Mandatory evaluation token endpoint: POST /api/eval/token
    Creates a fresh isolated user + profile and returns {"token": "<access_jwt>"}.
    """

    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_classes = [EvalTokenThrottle]

    def post(self, request):
        serializer = EvalTokenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        suffix = secrets.token_hex(8)
        username = f'eval_{suffix}'
        email = f'{username}@eval.twiggy.local'
        lat, lng = DEFAULT_CITY_COORDS[data['city']]

        with transaction.atomic():
            user = User.objects.create_user(
                username=username,
                email=email,
                password=secrets.token_urlsafe(32),
                is_eval=True,
            )
            user.set_unusable_password()
            user.save(update_fields=['password'])

            UserProfile.objects.create(
                user=user,
                city=data['city'],
                diet=data['diet'],
                allergens=data['allergens'],
                default_budget=data['budget'],
                latitude=lat,
                longitude=lng,
            )

        token = AccessToken.for_user(user)
        token.set_exp(lifetime=timedelta(seconds=settings.EVAL_ACCESS_TOKEN_LIFETIME_SECONDS))
        token['scope'] = 'eval'

        return Response({'token': str(token)}, status=status.HTTP_201_CREATED)
