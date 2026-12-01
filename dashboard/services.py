"""Numbers shown on the staff dashboard.

Every function here only reads data (it never changes anything). Each one
answers one question, so the view stays short and each query can be tested
on its own.
"""

from datetime import date

from django.db.models import Count, F, Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone

from inventory.models import Instrument
from issue_requests.models import IssueRequest, IssueRequestItem, UsageLog

# An instrument counts as "low" when 20% or less of its units are left.
LOW_STOCK_DIVISOR = 5


def overdue_requests():
    """Requests handed over whose return date has passed, most overdue first."""
    return (
        IssueRequest.objects.filter(
            status=IssueRequest.Status.ISSUED, due_at__lt=timezone.now()
        )
        .select_related("user")
        .prefetch_related("items__instrument")
        .order_by("due_at")
    )


def low_stock_instruments():
    """Issuable instruments that are out of stock or nearly so.

    Shared resources (is_bookable) are skipped: they are booked by time slot,
    so a unit count says nothing about them.
    """
    # quantity_available <= total / 5 is the same as "20% or less is left".
    return (
        Instrument.objects.filter(
            is_bookable=False,
            quantity_available__lte=F("quantity_total") / LOW_STOCK_DIVISOR,
        )
        .select_related("category")
        .order_by("quantity_available", "name")
    )


def summary_counts(overdue, low_stock):
    """The five numbers in the tiles at the top of the page."""
    return {
        "pending": IssueRequest.objects.filter(status=IssueRequest.Status.PENDING).count(),
        "issued": IssueRequest.objects.filter(status=IssueRequest.Status.ISSUED).count(),
        "overdue": len(overdue),
        "maintenance": Instrument.objects.filter(
            status=Instrument.Status.MAINTENANCE
        ).count(),
        "low_stock": len(low_stock),
    }


def _with_percent(rows, key):
    """Add a 0-100 `percent` to each row, relative to the largest value (for bars)."""
    biggest = max([row[key] for row in rows], default=0)
    for row in rows:
        row["percent"] = round(row[key] * 100 / biggest) if biggest else 0
    return rows


def top_instruments(limit=5):
    """Instruments handed out the most, by number of units (issued or returned requests)."""
    rows = (
        IssueRequestItem.objects.filter(
            request__status__in=[IssueRequest.Status.ISSUED, IssueRequest.Status.RETURNED]
        )
        .values("instrument_id", "instrument__name")
        .annotate(total=Sum("quantity"))
        .order_by("-total", "instrument__name")[:limit]
    )
    return _with_percent(
        [{"id": r["instrument_id"], "name": r["instrument__name"], "total": r["total"]} for r in rows],
        "total",
    )


def requests_per_month(months=6):
    """How many requests were made in each of the last `months` months, oldest first."""
    # First day of the current month, then step back one month at a time.
    today = timezone.localdate()
    year, month = today.year, today.month
    starts = []
    for _ in range(months):
        starts.append((year, month))
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    starts.reverse()

    first_year, first_month = starts[0]
    counted = (
        IssueRequest.objects.filter(requested_at__date__gte=date(first_year, first_month, 1))
        .annotate(month=TruncMonth("requested_at"))
        .values("month")
        .annotate(total=Count("id"))
    )
    by_month = {(r["month"].year, r["month"].month): r["total"] for r in counted}

    rows = []
    for year, month in starts:
        rows.append(
            {
                "label": date(year, month, 1).strftime("%b %Y"),
                "total": by_month.get((year, month), 0),
            }
        )
    return _with_percent(rows, "total")


def recent_activity(limit=10):
    """The newest usage log entries."""
    return UsageLog.objects.select_related("user", "instrument")[:limit]
