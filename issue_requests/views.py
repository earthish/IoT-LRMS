from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from inventory.models import Instrument
from users.permissions import student_required

from . import basket, services
from .forms import AddToBasketForm, SubmitRequestForm
from .models import IssueRequest

PAGE_SIZE = 10


def _card_url(request, instrument_id):
    """Where an inventory card's button returns to: the same search, page and card.

    Cards send `next`. It comes from the browser, so it is used only if it
    points to this site (never to another website). "" if there is none.
    """
    next_url = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(
        next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return f"{next_url}#item-{instrument_id}"
    return ""


@student_required
@require_POST
def basket_add(request, instrument_id):
    """'Add to request' on an inventory card or an instrument page (also used to
    change a quantity)."""
    instrument = get_object_or_404(Instrument, pk=instrument_id)
    form = AddToBasketForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Choose a quantity of at least 1.")
        return redirect("inventory:detail", pk=instrument.pk)

    quantity = form.cleaned_data["quantity"]
    reason = services.request_blocker(request.user, instrument, quantity)
    if reason:
        messages.error(request, reason)
        return redirect("inventory:detail", pk=instrument.pk)

    basket.set_item(request, instrument, quantity)
    card_url = _card_url(request, instrument.pk)
    if card_url:
        return redirect(card_url)  # the card itself shows the new quantity
    messages.success(request, f"Added {quantity} × {instrument.name} to your request.")
    return redirect("inventory:list")


@student_required
@require_POST
def basket_update(request, instrument_id):
    """Change a quantity from the basket page."""
    instrument = get_object_or_404(Instrument, pk=instrument_id)
    form = AddToBasketForm(request.POST)
    if form.is_valid():
        quantity = form.cleaned_data["quantity"]
        reason = services.request_blocker(request.user, instrument, quantity)
        if reason:
            messages.error(request, reason)
        else:
            basket.set_item(request, instrument, quantity)
    else:
        messages.error(request, "Choose a quantity of at least 1.")
    return redirect("issue_requests:basket")


@student_required
@require_POST
def basket_remove(request, instrument_id):
    basket.remove_item(request, instrument_id)
    return redirect(_card_url(request, instrument_id) or "issue_requests:basket")


@student_required
def basket_view(request):
    """Show the basket (GET) and submit it as a request (POST)."""
    items = basket.get_items(request)

    if request.method == "POST":
        form = SubmitRequestForm(request.POST)
        if form.is_valid():
            try:
                issue_request = services.create_request(
                    request.user,
                    items,
                    form.cleaned_data["purpose"],
                    form.cleaned_data["course_or_project"],
                    form.cleaned_data["duration_days"],
                )
            except services.RequestError as error:
                messages.error(request, str(error))
            else:
                basket.clear(request)
                messages.success(
                    request, f"{issue_request.reference} submitted. A lab assistant will review it."
                )
                return redirect("issue_requests:list")
    else:
        form = SubmitRequestForm(initial={"duration_days": 14})

    return render(
        request,
        "issue_requests/basket.html",
        {"items": items, "form": form, "max_loan_days": services.MAX_LOAN_DAYS},
    )


@student_required
@require_POST
def cancel_request(request, pk):
    # Only the student's own requests: anyone else's gives "not found".
    issue_request = get_object_or_404(IssueRequest, pk=pk, user=request.user)
    try:
        services.cancel(issue_request, request.user)
    except services.RequestError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"{issue_request.reference} cancelled.")
    return redirect("issue_requests:list")


@student_required
def my_requests(request):
    """The signed-in user's own requests only (never anyone else's)."""
    requests = (
        IssueRequest.objects.filter(user=request.user)
        .prefetch_related("items__instrument")
        .order_by("-requested_at")
    )
    page = Paginator(requests, PAGE_SIZE).get_page(request.GET.get("page"))
    return render(request, "issue_requests/my_requests.html", {"page": page})
