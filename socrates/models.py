from django.conf import settings
from django.db import models


class SocratesSuggestion(models.Model):
    """One answer Socrates gave to a student. Kept as a record of who asked what."""

    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="socrates_suggestions",
    )
    # A text copy of the stock list sent to the model, because stock changes later.
    available_components = models.TextField()
    # The optional one-line note from the student (max 200 characters).
    user_context = models.CharField(max_length=200, blank=True)
    suggestion_text = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"Suggestion for {self.requested_by.email} on {self.created_at:%Y-%m-%d}"
