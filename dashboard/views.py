from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render

from users.permissions import is_lab_assistant_or_above

from . import services


@login_required
def dashboard(request):
    """Overview for lab assistants and faculty. Students get a 403 (forbidden)."""
    # Checked on the server from the logged-in user's role, so hiding the
    # navbar link is only a convenience, not the protection.
    if not is_lab_assistant_or_above(request.user):
        raise PermissionDenied

    overdue = list(services.overdue_requests())
    low_stock = list(services.low_stock_instruments())
    context = {
        "counts": services.summary_counts(overdue, low_stock),
        "overdue": overdue,
        "low_stock": low_stock,
        "top_instruments": services.top_instruments(),
        "monthly": services.requests_per_month(),
        "activity": services.recent_activity(),
    }
    return render(request, "dashboard/dashboard.html", context)
