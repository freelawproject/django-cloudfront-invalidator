"""
URL configuration for sample project.
"""

from django.urls import include, path

urlpatterns = [
    path("", include("myapp.urls")),
]
