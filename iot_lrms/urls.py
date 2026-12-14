"""
URL configuration for iot_lrms project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/4.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path

from users.views import home
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from users.views import home

urlpatterns = [
    path('admin/', admin.site.urls),
    # Google login: /accounts/login/ and /accounts/google/login/callback/
    path('accounts/', include('allauth.urls')),
    # Landing page after login
    path('inventory/', include('inventory.urls')),
    path('requests/', include('issue_requests.urls')),
    path('dashboard/', include('dashboard.urls')),
    path('bookings/', include('bookings.urls')),
    # The only JSON API in the project (used by the Socrates chat window)
    path('api/socrates/', include('socrates.api_urls')),
    path('', home, name='home'),
]

# Serve uploaded photos while developing (DEBUG=True only; this adds nothing
# when DEBUG is off). A deployed site serves /media/ from its web server.
urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
