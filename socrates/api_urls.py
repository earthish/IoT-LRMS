from django.urls import path

from . import views

# The only JSON endpoint in the project (see "API conventions" in CLAUDE.md).
app_name = "socrates_api"

urlpatterns = [
    path("suggest/", views.SuggestView.as_view(), name="suggest"),
]
