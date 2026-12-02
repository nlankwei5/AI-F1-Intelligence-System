"""Typed, queryable copies of the high-volume F1 data (the raw stream lives in engine.StepRecord)."""

from django.db import models

from engine.models import Session


class LapRecord(models.Model):
    """One real lap by one car, as it happened."""

    session = models.ForeignKey(Session, on_delete=models.CASCADE, related_name="f1_laps")
    driver = models.CharField(max_length=5)
    lap = models.IntegerField()
    lap_time = models.FloatField(null=True)
    session_time = models.FloatField(null=True)
    compound = models.CharField(max_length=20, blank=True)
    tyre_age = models.FloatField(null=True)
    stint = models.IntegerField(null=True)
    pit_in = models.BooleanField(default=False)
    pit_out = models.BooleanField(default=False)
    position = models.IntegerField(null=True)
    track_status = models.CharField(max_length=10, blank=True)

    class Meta:
        unique_together = [("session", "driver", "lap")]
        ordering = ["lap", "position"]


class GhostLap(models.Model):
    """One lap of the user's car: simulated once the user takes control."""

    session = models.ForeignKey(Session, on_delete=models.CASCADE, related_name="f1_ghost_laps")
    driver = models.CharField(max_length=5)
    lap = models.IntegerField()
    lap_time = models.FloatField(null=True)
    session_time = models.FloatField(null=True)
    position = models.IntegerField(null=True)
    real_position = models.IntegerField(null=True)
    real_lap_time = models.FloatField(null=True)
    compound = models.CharField(max_length=20, blank=True)
    real_compound = models.CharField(max_length=20, blank=True)
    tyre_age = models.FloatField(null=True)
    gap_ahead = models.FloatField(null=True)
    pitted = models.BooleanField(default=False)
    real_pitted = models.BooleanField(default=False)
    pace_mode = models.CharField(max_length=10, default="normal")
    control = models.CharField(max_length=10, default="mirror")
    track = models.CharField(max_length=12, blank=True)

    class Meta:
        unique_together = [("session", "driver", "lap")]
        ordering = ["lap", "driver"]
