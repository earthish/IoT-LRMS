from django.urls import path

from . import views

app_name = "bookings"

urlpatterns = [
    path("", views.my_bookings, name="list"),
    path("book/<int:pk>/", views.book, name="book"),
    path("<int:pk>/cancel/", views.cancel, name="cancel"),
    # Staff pages (lab assistant and faculty)
    path("manage/", views.manage, name="manage"),
    path("manage/<int:pk>/approve/", views.approve, name="approve"),
    path("manage/<int:pk>/reject/", views.reject, name="reject"),
]
