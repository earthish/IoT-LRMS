from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateTimeRangeField, RangeBoundary, RangeOperators
from django.db import models

from inventory.models import Instrument


class TsTzRange(models.Func):
    """PostgreSQL's TSTZRANGE(start, end): turns two times into one time range,
    so the database can ask "do these two ranges overlap?"."""

    function = "TSTZRANGE"
    output_field = DateTimeRangeField()


# Statuses that hold the slot. A request waiting for approval does NOT: several
# students may ask for the same time and staff choose which one to approve.
# (Plain strings here because Meta below cannot see names defined inside the
# Booking class.)
HOLDS_SLOT = ["confirmed", "completed", "no_show"]


class Booking(models.Model):
    """One time slot on a shared resource such as the 3D printer."""

    class Kind(models.TextChoices):
        DAYTIME = "daytime", "Daytime"
        OVERNIGHT = "overnight", "Overnight"

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for approval"  # every booking made by a student
        CONFIRMED = "confirmed", "Approved"  # also used for staff bookings
        REJECTED = "rejected", "Rejected"
        CANCELLED = "cancelled", "Cancelled"
        COMPLETED = "completed", "Completed"
        NO_SHOW = "no_show", "No show"

    HOLDS_SLOT = HOLDS_SLOT  # so other code can write Booking.HOLDS_SLOT

    resource = models.ForeignKey(
        Instrument,
        on_delete=models.PROTECT,
        related_name="bookings",
        limit_choices_to={"is_bookable": True},
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="bookings"
    )
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.DAYTIME)
    purpose = models.CharField(max_length=200, help_text="What will be printed")
    start_time = models.DateTimeField()
    end_time = models.DateTimeField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    # Who approved or rejected it, and when.
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="reviewed_bookings",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    # Why staff rejected or cancelled it. Shown to the person who booked.
    staff_note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["start_time"]
        constraints = [
            models.CheckConstraint(
                check=models.Q(end_time__gt=models.F("start_time")),
                name="booking_ends_after_start",
            ),
            # The database itself refuses two approved bookings on the same
            # resource whose times overlap. The Python check in services.py only
            # gives a friendly message; this one also stops two staff members
            # approving clashing requests at the same moment. RangeBoundary() means "[start, end)":
            # a booking ending at 11:00 and the next starting at 11:00 are fine.
            ExclusionConstraint(
                name="no_overlapping_bookings",
                expressions=[
                    (TsTzRange("start_time", "end_time", RangeBoundary()), RangeOperators.OVERLAPS),
                    ("resource", RangeOperators.EQUAL),
                ],
                condition=models.Q(status__in=HOLDS_SLOT),
            ),
        ]

    def __str__(self):
        return f"{self.resource.name}, {self.start_time:%d %b %H:%M} ({self.user.email})"
