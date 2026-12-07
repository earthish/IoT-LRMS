from django.urls import path

from . import staff_views, views

app_name = "inventory"

urlpatterns = [
    path("", views.instrument_list, name="list"),
    path("<int:pk>/", views.instrument_detail, name="detail"),
    # Faculty only
    path("add/", staff_views.instrument_add, name="add"),
    path("<int:pk>/edit/", staff_views.instrument_edit, name="edit"),
    # Staff pages (lab assistant and faculty)
    path("maintenance/", staff_views.maintenance, name="maintenance"),
    path("<int:pk>/maintenance/start/", staff_views.maintenance_start, name="maintenance_start"),
    path("<int:pk>/maintenance/end/", staff_views.maintenance_end, name="maintenance_end"),
]
