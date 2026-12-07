from django.contrib import admin

from users.permissions import is_lab_assistant_or_above

from .models import SocratesSuggestion


@admin.register(SocratesSuggestion)
class SocratesSuggestionAdmin(admin.ModelAdmin):
    """A read-only record of the answers given. Entries are written by the app."""

    list_display = ("created_at", "requested_by", "user_context")
    list_filter = ("created_at",)
    search_fields = ("requested_by__email", "user_context", "suggestion_text")
    list_select_related = ("requested_by",)

    def has_module_permission(self, request):
        return is_lab_assistant_or_above(request.user)

    def has_view_permission(self, request, obj=None):
        return is_lab_assistant_or_above(request.user)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
