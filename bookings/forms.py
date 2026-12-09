from datetime import datetime, timedelta

from django import forms
from django.utils import timezone

from . import services
from .models import Booking


def _times(first, last):
    """Clock times every 30 minutes from `first` to `last`, as ("10:00", "10:00")."""
    choices = []
    moment = datetime.combine(datetime.today(), first)
    while moment.time() <= last:
        label = moment.strftime("%H:%M")
        choices.append((label, label))
        moment += timedelta(minutes=services.STEP_MINUTES)
    return choices


def _add(clock, minutes):
    return (datetime.combine(datetime.today(), clock) + timedelta(minutes=minutes)).time()


# A daytime slot starts at 9:30 at the earliest and ends at 17:00 at the latest.
START_CHOICES = _times(services.LAB_OPENS, _add(services.LAB_CLOSES, -services.STEP_MINUTES))
END_CHOICES = _times(_add(services.LAB_OPENS, services.STEP_MINUTES), services.LAB_CLOSES)


class BookingForm(forms.Form):
    kind = forms.ChoiceField(
        choices=Booking.Kind.choices, initial=Booking.Kind.DAYTIME, widget=forms.RadioSelect
    )
    date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    # Only used for daytime bookings; an overnight slot has fixed times.
    start = forms.ChoiceField(choices=START_CHOICES, required=False, initial="10:00")
    end = forms.ChoiceField(choices=END_CHOICES, required=False, initial="12:00")
    purpose = forms.CharField(
        min_length=10,
        max_length=200,
        widget=forms.Textarea(attrs={"rows": 2}),
        error_messages={"min_length": "Tell the lab what you will print (at least 10 characters)."},
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # The browser's date picker only offers days inside the booking window.
        today = timezone.localdate()
        self.fields["date"].widget.attrs.update(
            min=services.first_bookable_day().isoformat(),
            max=(today + timedelta(days=services.DAYS_AHEAD)).isoformat(),
        )

    def clean(self):
        """Turn date + times into start_time and end_time, then check the rules
        in services.py, so the same rules apply to the page and to any other
        code that books."""
        cleaned = super().clean()
        kind, day = cleaned.get("kind"), cleaned.get("date")
        if not kind or not day:
            return cleaned  # the field errors are already shown

        if kind == Booking.Kind.OVERNIGHT:
            start, end = services.overnight_times(day)
        else:
            if not cleaned.get("start") or not cleaned.get("end"):
                raise forms.ValidationError("Choose a start and end time.")
            start = services.at(day, datetime.strptime(cleaned["start"], "%H:%M").time())
            end = services.at(day, datetime.strptime(cleaned["end"], "%H:%M").time())

        try:
            services.check_times(kind, start, end)
        except services.BookingError as error:
            raise forms.ValidationError(str(error))
        cleaned["start_time"], cleaned["end_time"] = start, end
        return cleaned


class StaffNoteForm(forms.Form):
    """Reason when staff reject a request (required) or cancel a booking (optional)."""

    reason = forms.CharField(max_length=300, required=False)
