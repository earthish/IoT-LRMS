from rest_framework import serializers


class SuggestRequestSerializer(serializers.Serializer):
    """The JSON body of POST /api/socrates/suggest/ (DRF is used only for Socrates)."""

    context = serializers.CharField(
        max_length=200, required=False, allow_blank=True, default=""
    )

    def validate_context(self, value):
        # "One line": turn tabs and line breaks into single spaces.
        return " ".join(value.split())
