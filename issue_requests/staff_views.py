"""Pages where lab assistants and faculty handle issue requests.

These views only check the role, read the form and show messages. The workflow
rules (status order, stock, locking, usage log) stay in services.py.
"""

from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from users.permissions import is_lab_assistant_or_above

from . import services
from .forms import ConditionForm, RejectForm
from .models import IssueRequest

PAGE_SIZE = 20

# The filter tabs, in the order shown. The key is used in the URL (?status=...).
FILTERS = {
    "pending": "Pending",
    "approved": "Approved",
    "issued": "Issued",
    "overdue": "Overdue",
    "returned": "Returned",
    "rejected": "Rejected",
    "all": "All",
}


def staff_required(view):
    """Allow signed-in lab assistants and faculty only; others get a 403."""

    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not is_lab_assistant_or_above(request.user):
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapper


@staff_required
def manage_list(request):
    selected = request.GET.get("status")
    if selected not in FILTERS:
        selected = "pending"

    if selected == "overdue":
        # "Overdue" is not a stored status: it is issued and past the due date.
        requests = services.overdue_requests()
    else:
        requests = IssueRequest.objects.select_related("user").prefetch_related(
            "items__instrument"
        )
        if selected != "all":
            requests = requests.filter(status=selected)
        requests = requests.order_by("-requested_at")

    page = Paginator(requests, PAGE_SIZE).get_page(request.GET.get("page"))
    context = {"page": page, "filters": FILTERS, "selected": selected, "now": timezone.now()}
    return render(request, "issue_requests/manage_list.html", context)


@staff_required
def manage_detail(request, pk):
    issue_request = get_object_or_404(
        IssueRequest.objects.select_related("user", "reviewed_by").prefetch_related(
            "items__instrument"
        ),
        pk=pk,
    )
    is_overdue = (
        issue_request.status == IssueRequest.Status.ISSUED
        and issue_request.due_at < timezone.now()
    )
    context = {"issue_request": issue_request, "is_overdue": is_overdue}
    return render(request, "issue_requests/manage_detail.html", context)


def _run(request, pk, step, done_message, **extra):
    """Run one workflow step, report the result and go back to the request page."""
    issue_request = get_object_or_404(IssueRequest, pk=pk)
    try:
        step(issue_request, request.user, **extra)
    except services.RequestError as error:
        # e.g. someone else already handled it, or there is not enough stock
        messages.error(request, str(error))
    else:
        messages.success(request, f"{issue_request.reference} {done_message}.")
    return redirect("issue_requests:manage_detail", pk=pk)


# The four actions change data, so they accept POST only (with the CSRF token).


@staff_required
@require_POST
def approve(request, pk):
    return _run(request, pk, services.approve, "approved")


@staff_required
@require_POST
def reject(request, pk):
    form = RejectForm(request.POST)
    if not form.is_valid():
        messages.error(request, form.errors["reason"][0])
        return redirect("issue_requests:manage_detail", pk=pk)
    return _run(request, pk, services.reject, "rejected", reason=form.cleaned_data["reason"])


def _run_with_condition(request, pk, step, done_message):
    form = ConditionForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Keep the condition note under 500 characters.")
        return redirect("issue_requests:manage_detail", pk=pk)
    return _run(request, pk, step, done_message, condition=form.cleaned_data["condition"])


@staff_required
@require_POST
def issue(request, pk):
    return _run_with_condition(request, pk, services.issue, "marked as issued")


@staff_required
@require_POST
def mark_returned(request, pk):
    return _run_with_condition(request, pk, services.mark_returned, "marked as returned")
