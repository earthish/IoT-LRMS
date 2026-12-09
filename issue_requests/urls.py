from django.urls import path

from . import staff_views, views

app_name = "issue_requests"

urlpatterns = [
    path("", views.my_requests, name="list"),
    path("<int:pk>/cancel/", views.cancel_request, name="cancel"),
    path("basket/", views.basket_view, name="basket"),
    path("basket/add/<int:instrument_id>/", views.basket_add, name="basket_add"),
    path("basket/update/<int:instrument_id>/", views.basket_update, name="basket_update"),
    path("basket/remove/<int:instrument_id>/", views.basket_remove, name="basket_remove"),
    # Staff pages (lab assistant and faculty)
    path("manage/", staff_views.manage_list, name="manage_list"),
    path("manage/<int:pk>/", staff_views.manage_detail, name="manage_detail"),
    path("manage/<int:pk>/approve/", staff_views.approve, name="approve"),
    path("manage/<int:pk>/reject/", staff_views.reject, name="reject"),
    path("manage/<int:pk>/issue/", staff_views.issue, name="issue"),
    path("manage/<int:pk>/return/", staff_views.mark_returned, name="return"),
]
