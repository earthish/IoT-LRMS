"""Staff pages: maintenance (lab assistants and faculty), add/edit (faculty)."""

from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from issue_requests.services import units_on_loan, waiting_counts
from users.permissions import faculty_required, staff_required

from . import services
from .forms import InstrumentForm
from .models import Instrument

PAGE_SIZE = 20


@staff_required
def maintenance(request):
    """Instruments under maintenance, then all the others with a button to add one."""
    query = request.GET.get("q", "").strip()
    results = services.search_instruments(query)
    broken = [i for i in results if i.status == Instrument.Status.MAINTENANCE]
    others = [i for i in results if i.status != Instrument.Status.MAINTENANCE]

    # So staff can see, before clicking, how many requests would be rejected.
    waiting = waiting_counts()
    for instrument in others:
        instrument.waiting = waiting.get(instrument.pk, 0)

    page = Paginator(others, PAGE_SIZE).get_page(request.GET.get("page"))
    context = {"broken": broken, "page": page, "query": query}
    return render(request, "inventory/maintenance.html", context)


@staff_required
@require_POST
def maintenance_start(request, pk):
    instrument = get_object_or_404(Instrument, pk=pk)
    rejected = services.start_maintenance(instrument, request.user)
    message = f"{instrument.name} is now under maintenance."
    if rejected:
        message += f" {rejected} waiting request(s) rejected."
    messages.success(request, message)
    return redirect("inventory:maintenance")


@staff_required
@require_POST
def maintenance_end(request, pk):
    instrument = get_object_or_404(Instrument, pk=pk)
    # Only an instrument that is under maintenance can be brought back, so a
    # stale page cannot overwrite another status such as "reserved".
    if instrument.status == Instrument.Status.MAINTENANCE:
        services.end_maintenance(instrument)
        messages.success(request, f"{instrument.name} is available again.")
    return redirect("inventory:maintenance")


def _instrument_form_page(request, instrument):
    """Shared by add (instrument is None) and edit."""
    # Taken before the form runs, because validating copies the typed values
    # onto the instrument object.
    token = services.edit_token(instrument) if instrument else ""
    on_loan = units_on_loan(instrument) if instrument else 0

    form = InstrumentForm(request.POST or None, instance=instrument)
    if request.method == "POST" and form.is_valid():
        try:
            rejected = services.save_instrument(
                form, request.user, request.POST.get("seen", "")
            )
        except services.StockChanged:
            messages.error(
                request,
                "Stock or status changed while you were editing. Check the current values and save again.",
            )
            return redirect("inventory:edit", pk=instrument.pk)
        message = f"{form.instance.name} saved."
        if rejected:
            message += f" {rejected} waiting request(s) rejected."
        messages.success(request, message)
        return redirect("inventory:detail", pk=form.instance.pk)

    context = {
        "form": form,
        "is_new": instrument is None,
        "instrument_id": instrument.pk if instrument else None,
        # After a validation error, keep the token from when the page was opened.
        "seen": request.POST.get("seen", token),
        "on_loan": on_loan,
    }
    return render(request, "inventory/instrument_form.html", context)


@faculty_required
def instrument_add(request):
    return _instrument_form_page(request, None)


@faculty_required
def instrument_edit(request, pk):
    return _instrument_form_page(request, get_object_or_404(Instrument, pk=pk))
