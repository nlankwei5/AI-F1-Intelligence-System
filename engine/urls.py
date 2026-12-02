from django.urls import path
from rest_framework.routers import DefaultRouter

from .views import SessionViewSet, domains

router = DefaultRouter()
router.register(r"sessions", SessionViewSet, basename="session")

urlpatterns = [path("domains/", domains, name="domains"), *router.urls]
