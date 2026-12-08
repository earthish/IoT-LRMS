from django.contrib import admin

from users.permissions import is_lab_assistant_or_above

from .models import Booking


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ("resource", "user", "kind", "start_time", "end_time", "status")
    list_filter = ("status", "kind", "resource", "start_time")
    search_fields = ("user__email", "user__name", "resource__name", "purpose")
    list_select_related = ("resource", "user")
    date_hierarchy = "start_time"

    # Bookings are made on the site. Here staff only change the status, e.g. to
    # "completed" or "no show" after a slot. The overlap rule still applies:
    # the database refuses a change that would make two bookings overlap.
    readonly_fields = (
        "resource", "user", "kind", "purpose", "start_time", "end_time",
        "created_at", "reviewed_by", "reviewed_at", "staff_note",
    )

    def has_module_permission(self, request):
        return is_lab_assistant_or_above(request.user)

    def has_view_permission(self, request, obj=None):
        return is_lab_assistant_or_above(request.user)

    def has_change_permission(self, request, obj=None):
        return is_lab_assistant_or_above(request.user)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
