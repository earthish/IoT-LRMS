from django import template
from django.utils import timezone

from issue_requests.models import IssueRequest

from ..models import Booking

register = template.Library()


@register.inclusion_tag("bookings/_manage_switch.html")
def manage_switch(active):
    """The "Item requests / 3D printer bookings" switch at the top of both staff
    pages. `active` is "items" or "bookings". The counts are what is waiting
    for a decision."""
    return {
        "active": active,
        "item_count": IssueRequest.objects.filter(status=IssueRequest.Status.PENDING).count(),
        # Requests whose slot already started can no longer be approved.
        "booking_count": Booking.objects.filter(
            status=Booking.Status.PENDING, start_time__gt=timezone.now()
        ).count(),
    }
