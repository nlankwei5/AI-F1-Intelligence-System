from django.urls import path

from . import views

urlpatterns = [
    path("seasons/", views.seasons, name="f1-seasons"),
    path("races/", views.races, name="f1-races"),
    path("teams/", views.teams, name="f1-teams"),
    path("sessions/<uuid:session_id>/laps/", views.laps, name="f1-laps"),
]
