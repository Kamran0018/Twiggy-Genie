from django.shortcuts import render


def home(request):
    """Simple homepage for Twiggy Genie."""
    return render(request, 'home.html')
