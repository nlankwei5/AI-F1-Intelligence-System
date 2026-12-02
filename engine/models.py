"""
Domain-agnostic decision loop:

    Session ──< Entity
       │
       ├──< StepRecord      raw stream log (lets the processor rebuild state)
       ├──< Event           something worth knowing happened
       ├──< Recommendation  options + projections for a decision
       └──< Decision        what the human chose ──1 Outcome (what actually happened)

A domain pack (e.g. domains.f1) decides what a step, an event and an action mean.
"""

import uuid

from django.db import models


class Session(models.Model):
    class Status(models.TextChoices):
        QUEUED = "queued"
        LOADING = "loading"
        RUNNING = "running"
        PAUSED = "paused"
        AWAITING_DECISION = "awaiting_decision"
        FINISHED = "finished"
        FAILED = "failed"

    ACTIVE_STATUSES = (Status.LOADING, Status.RUNNING, Status.PAUSED, Status.AWAITING_DECISION)

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    domain = models.CharField(max_length=50)
    title = models.CharField(max_length=200, blank=True)
    config = models.JSONField(default=dict)
    status = models.CharField(max_length=30, choices=Status.choices, default=Status.QUEUED)
    speed = models.FloatField(default=10.0)
    pause_on_decision = models.BooleanField(default=True)
    current_step = models.IntegerField(default=0)
    total_steps = models.IntegerField(default=0)
    meta = models.JSONField(default=dict, blank=True)
    snapshot = models.JSONField(default=dict, blank=True)
    error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.domain}: {self.title or self.id}"


class Entity(models.Model):
    """Something being tracked: a car, a truck, a turbine."""

    session = models.ForeignKey(Session, on_delete=models.CASCADE, related_name="entities")
    key = models.CharField(max_length=50)
    label = models.CharField(max_length=200, blank=True)
    controlled = models.BooleanField(default=False, help_text="The user makes decisions for it")
    meta = models.JSONField(default=dict, blank=True)

    class Meta:
        unique_together = [("session", "key")]
        ordering = ["-controlled", "key"]

    def __str__(self):
        return self.key


class StepRecord(models.Model):
    session = models.ForeignKey(Session, on_delete=models.CASCADE, related_name="steps")
    step = models.IntegerField()
    kind = models.CharField(max_length=30, default="step")
    payload = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["step", "id"]
        indexes = [models.Index(fields=["session", "step"])]


class Event(models.Model):
    class Severity(models.TextChoices):
        INFO = "info"
        WARNING = "warning"
        CRITICAL = "critical"

    session = models.ForeignKey(Session, on_delete=models.CASCADE, related_name="events")
    entity = models.ForeignKey(Entity, on_delete=models.CASCADE, null=True, blank=True)
    step = models.IntegerField()
    kind = models.CharField(max_length=50)
    severity = models.CharField(max_length=10, choices=Severity.choices, default=Severity.INFO)
    title = models.CharField(max_length=300)
    detail = models.TextField(blank=True)
    payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-step", "-id"]
        indexes = [models.Index(fields=["session", "step"])]


class Recommendation(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending"
        DECIDED = "decided"
        EXPIRED = "expired"
        SUPERSEDED = "superseded"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(Session, on_delete=models.CASCADE, related_name="recommendations")
    entity = models.ForeignKey(Entity, on_delete=models.CASCADE, related_name="recommendations")
    event = models.ForeignKey(Event, on_delete=models.SET_NULL, null=True, blank=True)
    step = models.IntegerField()
    expires_step = models.IntegerField()
    kind = models.CharField(max_length=50)
    title = models.CharField(max_length=300)
    summary = models.TextField(blank=True)
    # [{key, label, action, projection: {...}, rationale}]
    options = models.JSONField(default=list)
    recommended_key = models.CharField(max_length=50)
    confidence = models.FloatField(default=0.0)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-step", "-created_at"]

    def option(self, key):
        return next((o for o in self.options if o["key"] == key), None)


class Decision(models.Model):
    class Source(models.TextChoices):
        RECOMMENDATION = "recommendation"  # user picked one of the options
        MANUAL = "manual"  # user acted without a prompt
        TIMEOUT = "timeout"  # nobody answered; the default (no change) stands

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(Session, on_delete=models.CASCADE, related_name="decisions")
    entity = models.ForeignKey(Entity, on_delete=models.CASCADE, related_name="decisions")
    recommendation = models.ForeignKey(
        Recommendation, on_delete=models.SET_NULL, null=True, blank=True, related_name="decisions"
    )
    step = models.IntegerField(help_text="Last processed step when the decision was taken")
    option_key = models.CharField(max_length=50, blank=True)
    action = models.JSONField()
    source = models.CharField(max_length=20, choices=Source.choices)
    followed_recommendation = models.BooleanField(null=True)
    predicted = models.JSONField(default=dict, blank=True)
    applied_step = models.IntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["step", "created_at"]


class Outcome(models.Model):
    decision = models.OneToOneField(Decision, on_delete=models.CASCADE, related_name="outcome")
    evaluated_step = models.IntegerField()
    actual = models.JSONField(default=dict)
    within_prediction = models.BooleanField(null=True)
    summary = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
