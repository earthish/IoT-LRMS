"""Role checks shared by the apps. Roles always come from the logged-in user
on the server, never from anything the browser sends."""

from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied


def is_faculty(user):
    return user.is_superuser or getattr(user, "role", None) == "faculty"


def is_lab_assistant_or_above(user):
    # getattr: the admin also asks about signed-out visitors (AnonymousUser has no role).
    return user.is_superuser or getattr(user, "role", None) in ("lab_assistant", "faculty")


def staff_required(view):
    """View decorator: signed-in lab assistants and faculty only; others get a 403."""

    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not is_lab_assistant_or_above(request.user):
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapper


def can_request(user):
    """Only students borrow items. Lab assistants and faculty handle the requests."""
    return getattr(user, "role", None) == "student"


def student_required(view):
    """View decorator for the basket and "My requests": students only."""

    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not can_request(request.user):
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapper


def faculty_required(view):
    """View decorator: faculty (and superusers) only; others get a 403."""

    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not is_faculty(request.user):
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapper
