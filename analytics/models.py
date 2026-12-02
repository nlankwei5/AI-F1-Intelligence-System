from django.db import models

from engine.models import Recommendation, Session


class Briefing(models.Model):
    """AI narration. The numbers come from the strategy models; the LLM explains them."""

    class Kind(models.TextChoices):
        RECOMMENDATION = "recommendation"
        CHAT = "chat"

    class Status(models.TextChoices):
        PENDING = "pending"
        COMPLETE = "complete"
        FALLBACK = "fallback"  # no API key or the call failed: templated text
        ERROR = "error"

    session = models.ForeignKey(Session, on_delete=models.CASCADE, related_name="briefings")
    recommendation = models.OneToOneField(
        Recommendation, on_delete=models.CASCADE, null=True, blank=True, related_name="briefing"
    )
    kind = models.CharField(max_length=20, choices=Kind.choices)
    question = models.TextField(blank=True)
    prompt = models.TextField(blank=True)
    response = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    model = models.CharField(max_length=100, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.kind} briefing ({self.status})"
