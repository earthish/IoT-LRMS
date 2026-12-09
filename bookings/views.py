"""Booking pages. The views check who may do what, read the form and show
messages; the booking rules and locking stay in services.py."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from inventory.models import Instrument
from users.permissions import is_lab_assistant_or_above, staff_required

from . import services
from .forms import BookingForm, StaffNoteForm
from .models import Booking

HISTORY_PAGE_SIZE = 10

# Tabs on the staff page. The key is used in the URL (?show=...).
MANAGE_TABS = {"waiting": "Waiting", "upcoming": "Upcoming", "past": "Past"}
ACTIVE = [Booking.Status.PENDING, Booking.Status.CONFIRMED]


def _bookable():
    return Instrument.objects.filter(is_bookable=True, is_retired=False).order_by("name")


# ---- Everyone signed in ------------------------------------------------------

@login_required
def my_bookings(request):
    now = timezone.now()
    mine = Booking.objects.filter(user=request.user).select_related("resource")
    upcoming = mine.filter(status__in=ACTIVE, end_time__gt=now).order_by("start_time")
    history = mine.exclude(pk__in=upcoming.values("pk")).order_by("-start_time")
    context = {
        "resources": _bookable(),
        "upcoming": upcoming,
        "history": Paginator(history, HISTORY_PAGE_SIZE).get_page(request.GET.get("page")),
        "now": now,
    }
    if is_lab_assistant_or_above(request.user):
        context["waiting_count"] = Booking.objects.filter(
            status=Booking.Status.PENDING, start_time__gt=now
        ).count()
    return render(request, "bookings/my_bookings.html", context)


@login_required
def book(request, pk):
    resource = get_object_or_404(_bookable(), pk=pk)
    form = BookingForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            booking = services.create_booking(
                request.user, resource, data["kind"], data["start_time"], data["end_time"], data["purpose"]
            )
        except services.BookingError as error:
            form.add_error(None, str(error))
        else:
            if booking.status == Booking.Status.CONFIRMED:
                messages.success(request, f"{resource.name} booked.")
            else:
                messages.success(request, "Request sent. Lab staff will approve or reject it.")
            return redirect("bookings:list")

    context = {
        "resource": resource,
        "form": form,
        # Drawn as a timeline for the chosen date by the script in book.html.
        "timeline": {
            "taken": services.taken_slots(resource),
            "now": timezone.localtime().strftime("%Y-%m-%dT%H:%M"),
            "opens": services.LAB_OPENS.strftime("%H:%M"),
            "closes": services.LAB_CLOSES.strftime("%H:%M"),
            "max_minutes": int(services.MAX_DAYTIME_LENGTH.total_seconds() // 60),
        },
        "needs_approval": not is_lab_assistant_or_above(request.user),
    }
    return render(request, "bookings/book.html", context)


@login_required
@require_POST
def cancel(request, pk):
    booking = get_object_or_404(Booking, pk=pk)
    is_staff = is_lab_assistant_or_above(request.user)
    # The person who booked, or staff. Decided here on the server, never by the page.
    if booking.user != request.user and not is_staff:
        raise PermissionDenied
    form = StaffNoteForm(request.POST)
    reason = form.cleaned_data["reason"] if is_staff and form.is_valid() else ""
    try:
        services.cancel(booking, request.user, reason)
    except services.BookingError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Booking cancelled.")
    if booking.user != request.user:
        return redirect("bookings:manage")
    return redirect("bookings:list")


# ---- Lab assistants and faculty ----------------------------------------------

@staff_required
def manage(request):
    selected = request.GET.get("show")
    if selected not in MANAGE_TABS:
        selected = "waiting"
    now = timezone.now()
    bookings = Booking.objects.select_related("resource", "user", "reviewed_by")
    if selected == "waiting":
        # Requests whose slot has started can no longer be approved, so they are left out.
        bookings = bookings.filter(status=Booking.Status.PENDING, start_time__gt=now).order_by("start_time")
    elif selected == "upcoming":
        bookings = bookings.filter(status=Booking.Status.CONFIRMED, end_time__gt=now).order_by("start_time")
    else:
        bookings = bookings.exclude(status__in=ACTIVE, end_time__gt=now).order_by("-start_time")

    page = Paginator(bookings, 20).get_page(request.GET.get("page"))
    if selected == "waiting":
        # Show staff which waiting requests compete for the same time.
        for booking in page.object_list:
            booking.clash_count = services.clashing_requests(booking).count()
    context = {"page": page, "tabs": MANAGE_TABS, "selected": selected, "now": now}
    return render(request, "bookings/manage.html", context)


@staff_required
@require_POST
def approve(request, pk):
    booking = get_object_or_404(Booking, pk=pk)
    try:
        services.approve(booking, request.user)
    except services.BookingError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"Approved {booking.user.display_name}'s booking.")
    return redirect("bookings:manage")


@staff_required
@require_POST
def reject(request, pk):
    booking = get_object_or_404(Booking, pk=pk)
    form = StaffNoteForm(request.POST)
    reason = form.cleaned_data["reason"] if form.is_valid() else ""
    try:
        services.reject(booking, request.user, reason)
    except services.BookingError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"Rejected {booking.user.display_name}'s request.")
    return redirect("bookings:manage")
