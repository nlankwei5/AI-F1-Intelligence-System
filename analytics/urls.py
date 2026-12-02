from django.urls import path

from .views import ask

urlpatterns = [path("sessions/<uuid:session_id>/ask/", ask, name="session-ask")]
