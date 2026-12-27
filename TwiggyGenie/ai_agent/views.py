from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.views.decorators.csrf import ensure_csrf_cookie


@login_required
@ensure_csrf_cookie
def chat_dashboard(request):
    """Render the authenticated Twiggy Genie Chat Dashboard."""
    return render(request, 'ai_agent/dashboard.html')
