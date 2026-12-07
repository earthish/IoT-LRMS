from django.contrib import admin

from issue_requests.services import reject_for_maintenance

from users.permissions import is_faculty, is_lab_assistant_or_above

from .models import Category, Instrument


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name",)
    search_fields = ("name",)

    # Permissions come from the user's role, not from Django's per-model
    # permission checkboxes. Only faculty manage categories.
    def has_module_permission(self, request):
        return is_lab_assistant_or_above(request.user)

    def has_view_permission(self, request, obj=None):
        return is_lab_assistant_or_above(request.user)

    def has_add_permission(self, request):
        return is_faculty(request.user)

    def has_change_permission(self, request, obj=None):
        return is_faculty(request.user)

    def has_delete_permission(self, request, obj=None):
        return is_faculty(request.user)


@admin.register(Instrument)
class InstrumentAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "category",
        "status",
        "quantity_available",
        "quantity_total",
        "is_bookable",
        "is_retired",
    )
    list_filter = ("status", "category", "is_bookable", "is_retired")
    search_fields = ("name", "description")
    list_select_related = ("category",)

    # Faculty manage inventory (add, edit, delete). Lab assistants can view
    # everything and change only the status (e.g. mark under maintenance).
    def has_module_permission(self, request):
        return is_lab_assistant_or_above(request.user)

    def has_view_permission(self, request, obj=None):
        return is_lab_assistant_or_above(request.user)

    def has_add_permission(self, request):
        return is_faculty(request.user)

    def has_change_permission(self, request, obj=None):
        return is_lab_assistant_or_above(request.user)

    def has_delete_permission(self, request, obj=None):
        return is_faculty(request.user)

    def save_model(self, request, obj, form, change):
        # Same rule as the site's maintenance page: setting "under maintenance"
        # here also rejects the requests still waiting for this instrument.
        if (
            change
            and "status" in form.changed_data
            and obj.status == Instrument.Status.MAINTENANCE
        ):
            rejected = reject_for_maintenance(obj, request.user)
            if rejected:
                self.message_user(request, f"{rejected} waiting request(s) rejected.")
        super().save_model(request, obj, form, change)

    def get_readonly_fields(self, request, obj=None):
        # Retiring and restoring happen on the site, where waiting requests
        # are handled; here the flag is only shown.
        if is_faculty(request.user):
            return ("is_retired",)
        # Lab assistants: every field except status is read-only. (Read the
        # model's fields directly: get_fields() calls this method and would loop.)
        return tuple(
            f.name for f in self.model._meta.fields if f.name not in ("id", "status")
        )
