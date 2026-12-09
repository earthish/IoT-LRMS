"""Booking rules for shared resources such as the 3D printer.

Two kinds of booking:
- Daytime: inside lab hours (9:30 to 17:00, Monday to Friday), up to 4 hours,
  in 30-minute steps.
- Overnight: always from 17:00 until 9:30 on the next working day (Friday
  night runs until Monday). One upcoming overnight per person.

A student's booking is a request: a lab assistant or faculty member approves
or rejects it. Several students may ask for the same time; staff pick one,
and approving it rejects the other requests that clash with it. Bookings made
by staff are approved at once.

Approved bookings never overlap. That is checked here, to give a clear
message, and by the database constraint in models.py, which also covers two
staff members approving clashing requests at the same moment.
"""

from datetime import datetime, time, timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from inventory.models import Instrument
from issue_requests.models import UsageLog
from users.permissions import is_lab_assistant_or_above

from .models import Booking

LAB_OPENS = time(9, 30)
LAB_CLOSES = time(17, 0)
MAX_DAYTIME_LENGTH = timedelta(hours=4)
STEP_MINUTES = 30
DAYS_AHEAD = 14

TAKEN_MESSAGE = "That time overlaps an approved booking. Pick a free slot."
CLASH_REASON = "Another booking was approved for this time."


class BookingError(Exception):
    """A rule was broken. The message is safe to show to the user."""


# ---- Times -------------------------------------------------------------------

def at(day, clock):
    """A date plus a clock time, in the lab's time zone (TIME_ZONE in settings)."""
    return timezone.make_aware(datetime.combine(day, clock))


def is_working_day(day):
    return day.weekday() < 5  # Monday is 0, Saturday 5, Sunday 6


def next_working_day(day):
    day += timedelta(days=1)
    while not is_working_day(day):
        day += timedelta(days=1)
    return day


def overnight_times(day):
    """Start and end of the overnight slot that begins on `day`."""
    return at(day, LAB_CLOSES), at(next_working_day(day), LAB_OPENS)


def check_times(kind, start, end):
    """Raise BookingError if the times break a rule. Changes nothing."""
    now = timezone.now()
    start_local = timezone.localtime(start)
    end_local = timezone.localtime(end)
    day = start_local.date()

    if end <= start:
        raise BookingError("The end time must be after the start time.")
    if start <= now:
        raise BookingError("You cannot book a time that has already started.")
    if day > timezone.localdate() + timedelta(days=DAYS_AHEAD):
        raise BookingError(f"You can book at most {DAYS_AHEAD} days ahead.")
    if not is_working_day(day):
        raise BookingError("The lab is closed on Saturday and Sunday.")

    if kind == Booking.Kind.OVERNIGHT:
        if (start, end) != overnight_times(day):
            raise BookingError("An overnight slot runs from 17:00 to 9:30 the next working day.")
        return

    if end_local.date() != day:
        raise BookingError("A daytime booking must start and end on the same day.")
    if start_local.time() < LAB_OPENS or end_local.time() > LAB_CLOSES:
        raise BookingError("Daytime bookings must be within lab hours, 9:30 to 17:00.")
    if end - start > MAX_DAYTIME_LENGTH:
        raise BookingError("A daytime booking can be at most 4 hours. Use an overnight slot for longer prints.")
    for moment in (start_local, end_local):
        if moment.minute % STEP_MINUTES or moment.second or moment.microsecond:
            raise BookingError("Times must be on the hour or half hour, e.g. 10:00 or 10:30.")


# ---- Reading -----------------------------------------------------------------

def overlapping(resource, start, end, statuses=Booking.HOLDS_SLOT):
    """Bookings of `resource` with one of `statuses` that overlap [start, end).

    Two ranges overlap when each one starts before the other ends. By default
    only approved bookings, the ones that hold the slot.
    """
    return Booking.objects.filter(
        resource=resource,
        status__in=statuses,
        start_time__lt=end,
        end_time__gt=start,
    )


def clashing_requests(booking):
    """Other requests still waiting for approval that overlap `booking`."""
    return overlapping(
        booking.resource, booking.start_time, booking.end_time, [Booking.Status.PENDING]
    ).exclude(pk=booking.pk)


def has_upcoming_overnight(user):
    return Booking.objects.filter(
        user=user,
        kind=Booking.Kind.OVERNIGHT,
        status__in=[Booking.Status.PENDING, Booking.Status.CONFIRMED],
        end_time__gt=timezone.now(),
    ).exists()


# ---- Changes -----------------------------------------------------------------

def _log(booking, action, note):
    UsageLog.objects.create(
        user=booking.user, instrument=booking.resource, action=action, note=note
    )


def _describe(booking):
    start = timezone.localtime(booking.start_time)
    end = timezone.localtime(booking.end_time)
    return f"{booking.get_kind_display()} booking {start:%d %b %H:%M} to {end:%d %b %H:%M}"


def create_booking(user, resource, kind, start, end, purpose):
    """Book `resource`. Returns the Booking or raises BookingError."""
    check_times(kind, start, end)

    with transaction.atomic():
        # Locking the resource row makes bookings for it happen one at a time,
        # so the checks below cannot be passed by two people at once.
        resource = Instrument.objects.select_for_update().get(pk=resource.pk)
        if not resource.is_bookable or resource.is_retired:
            raise BookingError(f"{resource.name} cannot be booked.")
        if resource.status == Instrument.Status.MAINTENANCE:
            raise BookingError(f"{resource.name} is under maintenance.")
        if overlapping(resource, start, end).exists():
            raise BookingError(TAKEN_MESSAGE)
        mine = [Booking.Status.PENDING, Booking.Status.CONFIRMED]
        if overlapping(resource, start, end, mine).filter(user=user).exists():
            raise BookingError("You already have a booking or request that overlaps this time.")
        if kind == Booking.Kind.OVERNIGHT and has_upcoming_overnight(user):
            raise BookingError("You already have an upcoming overnight booking.")

        is_staff = is_lab_assistant_or_above(user)
        booking = Booking(
            resource=resource, user=user, kind=kind, purpose=purpose,
            start_time=start, end_time=end, status=Booking.Status.PENDING,
        )
        if is_staff:
            # Staff do not need anyone's approval.
            _save_approved(booking, user)
        else:
            booking.save()
            _log(booking, UsageLog.Action.BOOKED, f"{_describe(booking)}, waiting for approval")
    return booking


def _save_approved(booking, staff):
    """Save `booking` as approved and reject the waiting requests that clash.

    The caller has locked the resource row, so approvals for one resource
    happen one at a time.
    """
    is_new = booking.pk is None
    booking.status = Booking.Status.CONFIRMED
    booking.reviewed_by = staff
    booking.reviewed_at = timezone.now()
    try:
        # Inner block: if the database refuses, only this save is undone.
        with transaction.atomic():
            booking.save()
    except IntegrityError:
        # The overlap constraint caught something the check before it missed.
        raise BookingError(TAKEN_MESSAGE)

    if is_new:
        _log(booking, UsageLog.Action.BOOKED, f"{_describe(booking)}, booked by staff")
    else:
        _log(booking, UsageLog.Action.APPROVED, f"{_describe(booking)} approved by {staff.email}")

    for other in clashing_requests(booking).select_for_update():
        _mark_rejected(other, staff, CLASH_REASON)


def _lock(booking, allowed_statuses):
    locked = Booking.objects.select_for_update().get(pk=booking.pk)
    if locked.status not in allowed_statuses:
        raise BookingError(f"This booking is already {locked.get_status_display().lower()}.")
    return locked


def approve(booking, staff):
    """Approve a waiting request. Waiting requests that clash with it are
    rejected, so their students know at once."""
    with transaction.atomic():
        # Lock order: resource first, then bookings (same as create_booking).
        resource = Instrument.objects.select_for_update().get(pk=booking.resource_id)
        locked = _lock(booking, [Booking.Status.PENDING])
        if locked.start_time <= timezone.now():
            raise BookingError("This slot has already started, so it can no longer be approved.")
        if resource.status == Instrument.Status.MAINTENANCE:
            raise BookingError(f"{resource.name} is under maintenance.")
        if overlapping(resource, locked.start_time, locked.end_time).exists():
            raise BookingError("Another booking was already approved for this time.")
        _save_approved(locked, staff)
    return locked


def _mark_rejected(locked, staff, reason):
    locked.status = Booking.Status.REJECTED
    locked.reviewed_by = staff
    locked.reviewed_at = timezone.now()
    locked.staff_note = reason
    locked.save(update_fields=["status", "reviewed_by", "reviewed_at", "staff_note"])
    _log(locked, UsageLog.Action.REJECTED, f"{_describe(locked)} rejected by {staff.email}: {reason}")


def reject(booking, staff, reason):
    """Reject a waiting request. The reason is shown to the student."""
    reason = reason.strip()
    if not reason:
        raise BookingError("Give a reason for rejecting.")
    with transaction.atomic():
        locked = _lock(booking, [Booking.Status.PENDING])
        _mark_rejected(locked, staff, reason)
    return locked


def cancel(booking, by_user, reason=""):
    """Cancel before the slot starts. The view checks that `by_user` is the
    booker or staff; the reason (staff only) is shown to the booker."""
    with transaction.atomic():
        locked = _lock(booking, [Booking.Status.PENDING, Booking.Status.CONFIRMED])
        if locked.start_time <= timezone.now():
            raise BookingError("This slot has already started, so it can no longer be cancelled.")
        locked.status = Booking.Status.CANCELLED
        locked.staff_note = reason
        locked.save(update_fields=["status", "staff_note"])
        _log(locked, UsageLog.Action.CANCELLED, f"{_describe(locked)} cancelled by {by_user.email}")
    return locked


def cancel_future_bookings(resource, staff, reason):
    """Cancel every booking of `resource` that has not started yet.

    Used when the resource goes under maintenance or is retired. A booking
    that is already running is left alone, like issued items. Returns how
    many were cancelled.
    """
    with transaction.atomic():
        # Lock order: resource first, then its bookings, the same order as
        # create_booking, so the two cannot deadlock.
        Instrument.objects.select_for_update().get(pk=resource.pk)
        waiting = Booking.objects.select_for_update().filter(
            resource=resource,
            status__in=[Booking.Status.PENDING, Booking.Status.CONFIRMED],
            start_time__gt=timezone.now(),
        )
        count = 0
        for booking in waiting:
            booking.status = Booking.Status.CANCELLED
            booking.staff_note = reason
            booking.save(update_fields=["status", "staff_note"])
            _log(booking, UsageLog.Action.CANCELLED, f"{_describe(booking)} cancelled by {staff.email}: {reason}")
            count += 1
    return count


# ---- Pages -------------------------------------------------------------------

def first_bookable_day():
    """Today, or tomorrow once the lab has closed (nothing is left to book today:
    even the overnight slot starts at closing time)."""
    now = timezone.localtime()
    if now.time() < LAB_CLOSES:
        return now.date()
    return now.date() + timedelta(days=1)


def taken_slots(resource):
    """The approved bookings from now to DAYS_AHEAD days ahead, as plain data.

    The booking page puts this list into the HTML (json_script), and a small
    script draws the timeline for whichever date the student picks, e.g.
    [{"date": "2026-12-14", "kind": "daytime", "start": "10:00", "end": "12:00"}].
    An overnight booking is listed under the date it starts.
    """
    last_day = timezone.localdate() + timedelta(days=DAYS_AHEAD)
    bookings = Booking.objects.filter(
        resource=resource,
        status__in=Booking.HOLDS_SLOT,
        end_time__gt=timezone.now(),
        start_time__lt=at(last_day + timedelta(days=1), time(0, 0)),
    )
    slots = []
    for booking in bookings:
        start = timezone.localtime(booking.start_time)
        end = timezone.localtime(booking.end_time)
        slots.append({
            "date": start.date().isoformat(),
            "kind": booking.kind,
            "start": start.strftime("%H:%M"),
            "end": end.strftime("%H:%M"),
        })
    return slots
