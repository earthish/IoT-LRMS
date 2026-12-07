from django.urls import path

from . import views

app_name = "socrates"

urlpatterns = [
    path("", views.page, name="page"),
]
