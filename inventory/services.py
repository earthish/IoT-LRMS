"""Inventory business logic: stock badges, search, filters and sorting.

The lab has a few hundred items at most, so we load the matching rows and do
the stock-level filtering and sorting in plain Python. That keeps the rules
easy to read and explain.
"""

from collections import namedtuple

from django.db import transaction
from django.db.models import Q

from bookings.services import cancel_future_bookings
from issue_requests.services import (
    reject_for_maintenance,
    reject_waiting_requests,
    units_on_loan,
)

from .models import Instrument

# An instrument counts as "low stock" when 3 or fewer units are left,
# or when 20% or less of the total is left.
LOW_STOCK_UNITS = 3
LOW_STOCK_PERCENT = 20

# key: used by the availability filter. label: shown on the card.
# tone: which colours the template uses (blue, warn or idle).
Badge = namedtuple("Badge", ["key", "label", "tone"])

SORT_OPTIONS = {
    "name": "Name (A–Z)",
    "avail": "Most available",
    "scarce": "Least available",
}

AVAILABILITY_OPTIONS = {
    "available": "Available",
    "low": "Low stock",
    "out": "Out of stock",
}


def is_low_stock(instrument):
    """The one low-stock rule, used by the inventory pages and the dashboard.

    Also true when nothing is left. Whole numbers only (no decimals), so
    exactly 20% counts as low.
    """
    available = instrument.quantity_available
    total = instrument.quantity_total
    return available <= LOW_STOCK_UNITS or available * 100 <= total * LOW_STOCK_PERCENT


def get_badge(instrument):
    """The status shown on a card.

    A status set by staff (in use, maintenance, reserved) always wins. When
    the status is "available", the badge depends on how many units are left.
    """
    if instrument.status != Instrument.Status.AVAILABLE:
        tones = {
            Instrument.Status.IN_USE: "warn",
            Instrument.Status.MAINTENANCE: "idle",
            Instrument.Status.RESERVED: "blue",
        }
        return Badge(
            instrument.status,
            instrument.get_status_display(),
            tones[instrument.status],
        )

    # A shared machine (the 3D printer) is booked by time slot, not taken away,
    # so it is never "low" or "out of stock".
    if instrument.is_bookable:
        return Badge("available", "Available", "blue")
    if instrument.quantity_available == 0:
        return Badge("out", "Out of stock", "idle")
    if is_low_stock(instrument):
        return Badge("low", "Low stock", "warn")
    return Badge("available", "Available", "blue")


def _fill_ratio(instrument):
    if instrument.quantity_total == 0:
        return 0
    return instrument.quantity_available / instrument.quantity_total


def search_instruments(query="", category_id=None, availability="", sort="name"):
    """Return a list of instruments (each with a .badge) matching the filters."""
    instruments = Instrument.objects.filter(is_retired=False).select_related("category")

    if query:
        instruments = instruments.filter(
            Q(name__icontains=query)
            | Q(description__icontains=query)
            | Q(category__name__icontains=query)
        )
    if category_id:
        instruments = instruments.filter(category_id=category_id)

    results = list(instruments)
    for instrument in results:
        instrument.badge = get_badge(instrument)

    if availability:
        results = [i for i in results if i.badge.key == availability]

    # Python's sort is stable, so sort by name first and the name order is
    # kept for items that tie on the second sort.
    results.sort(key=lambda i: i.name.lower())
    if sort == "avail":
        results.sort(key=_fill_ratio, reverse=True)
    elif sort == "scarce":
        results.sort(key=_fill_ratio)
    return results


def start_maintenance(instrument, staff):
    """Put an instrument under maintenance and reject the requests waiting for it.

    Returns how many requests were rejected. Both changes happen together or not
    at all. Requests are locked before the instrument, the same order issue()
    uses, so the two cannot deadlock.
    """
    with transaction.atomic():
        rejected = reject_for_maintenance(instrument, staff)
        cancel_future_bookings(instrument, staff, f"{instrument.name} is under maintenance.")
        instrument.status = Instrument.Status.MAINTENANCE
        instrument.save(update_fields=["status"])
    return rejected


def end_maintenance(instrument):
    """Make it available again. Rejected requests stay rejected."""
    instrument.status = Instrument.Status.AVAILABLE
    instrument.save(update_fields=["status"])


class StockChanged(Exception):
    """The instrument changed while someone had the edit form open."""


def edit_token(instrument):
    """The values that other actions (issue, return, maintenance) can change.

    The edit form remembers them from when the page was opened.
    """
    return f"{instrument.status}:{instrument.quantity_available}"


def save_instrument(form, staff, seen_token=""):
    """Save the add/edit form. Returns how many waiting requests were rejected.

    Editing: refuse if stock or status changed since the page was opened,
    otherwise the old numbers on screen would overwrite the new ones. Setting
    "under maintenance" follows the same rule as the maintenance page.
    """
    instrument = form.instance
    rejected = 0
    with transaction.atomic():
        if instrument.pk:
            # Requests are locked before the instrument, the same order as issue().
            if (
                "status" in form.changed_data
                and instrument.status == Instrument.Status.MAINTENANCE
            ):
                rejected = reject_for_maintenance(instrument, staff)
                cancel_future_bookings(instrument, staff, f"{instrument.name} is under maintenance.")
            current = Instrument.objects.select_for_update().get(pk=instrument.pk)
            if edit_token(current) != seen_token:
                raise StockChanged  # leaving the block undoes the rejections too
        form.save()
    return rejected


class CannotRemove(Exception):
    """The message is safe to show to the user."""


def has_history(instrument):
    """True if any request or usage log mentions it."""
    return instrument.request_items.exists() or instrument.usage_logs.exists()


def delete_or_retire(instrument, staff):
    """Remove an instrument from the lab. Returns (was_deleted, rejected_count).

    Never used: deleted for good. Has history: only hidden ("retired"), and the
    requests still waiting for it are rejected. Refused while units are issued.
    """
    with transaction.atomic():
        # Requests are locked before the instrument, the same order as issue().
        rejected = reject_waiting_requests(
            instrument, staff, f"{instrument.name} has been removed from the lab inventory."
        )
        locked = Instrument.objects.select_for_update().get(pk=instrument.pk)
        on_loan = units_on_loan(locked)
        if on_loan:
            # Raising inside the block also undoes the rejections above.
            raise CannotRemove(
                f"{locked.name} cannot be removed: {on_loan} unit(s) are still issued."
            )
        if not has_history(locked):
            locked.delete()
            return True, rejected
        cancel_future_bookings(locked, staff, f"{locked.name} has been removed from the lab inventory.")
        locked.is_retired = True
        locked.save(update_fields=["is_retired"])
    return False, rejected


def restore(instrument):
    """Bring a retired instrument back. Rejected requests stay rejected."""
    instrument.is_retired = False
    instrument.save(update_fields=["is_retired"])
