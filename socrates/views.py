from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from . import services
from .serializers import SuggestRequestSerializer


@login_required
def page(request):
    """The page with the "Seek guidance" button. Any signed-in user may open it."""
    return render(request, "socrates/socrates.html")


class SuggestThrottle(UserRateThrottle):
    # The rate (5 per hour) is set in settings.py under DEFAULT_THROTTLE_RATES.
    scope = "socrates"


class SuggestView(APIView):
    """POST /api/socrates/suggest/ with optional {"context": "..."}.

    Login is required (session, the same one the website uses). Signed-out
    callers get 403; asking more than the hourly limit gets 429.
    """

    throttle_classes = [SuggestThrottle]

    def post(self, request):
        serializer = SuggestRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        text, is_fallback = services.suggest(
            request.user, serializer.validated_data["context"]
        )
        # Even when the AI is down we answer 200 with the friendly message.
        return Response({"suggestion": text, "fallback": is_fallback})
