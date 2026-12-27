"""Safe production error handlers returning JSON for /api/* and clean responses for HTML."""

from django.http import HttpResponse, JsonResponse


def _is_api(request) -> bool:
    return (request.path or '').startswith('/api/')


def bad_request_view(request, exception=None):
    if _is_api(request):
        return JsonResponse({'code': 'BAD_REQUEST', 'message': 'Invalid request.'}, status=400)
    return HttpResponse('<h1>400 — Bad Request</h1><p>Please check your input and try again.</p>', status=400)


def permission_denied_view(request, exception=None):
    if _is_api(request):
        return JsonResponse({'code': 'FORBIDDEN', 'message': 'Permission denied.'}, status=403)
    return HttpResponse('<h1>403 — Forbidden</h1><p>You do not have permission to access this resource.</p>', status=403)


def page_not_found_view(request, exception=None):
    if _is_api(request):
        return JsonResponse({'code': 'NOT_FOUND', 'message': 'Resource not found.'}, status=404)
    return HttpResponse('<h1>404 — Not Found</h1><p>The page you requested does not exist.</p>', status=404)


def server_error_view(request):
    if _is_api(request):
        return JsonResponse({'code': 'INTERNAL_ERROR', 'message': 'An unexpected server error occurred.'}, status=500)
    return HttpResponse('<h1>500 — Server Error</h1><p>Something went wrong. Please try again shortly.</p>', status=500)
