from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/", include("engine.urls")),
    path("api/v1/f1/", include("domains.f1.urls")),
    path("api/v1/", include("ingestion.urls")),
    path("api/v1/", include("analytics.urls")),
]
