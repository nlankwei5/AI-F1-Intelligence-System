from django.contrib import admin

from .models import Decision, Entity, Event, Outcome, Recommendation, Session


@admin.register(Session)
class SessionAdmin(admin.ModelAdmin):
    list_display = ["id", "domain", "title", "status", "current_step", "total_steps", "speed", "created_at"]
    list_filter = ["domain", "status"]


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ["session", "step", "entity", "kind", "severity", "title"]
    list_filter = ["kind", "severity"]


@admin.register(Recommendation)
class RecommendationAdmin(admin.ModelAdmin):
    list_display = ["session", "step", "entity", "kind", "recommended_key", "confidence", "status"]
    list_filter = ["kind", "status"]


@admin.register(Decision)
class DecisionAdmin(admin.ModelAdmin):
    list_display = ["session", "step", "entity", "option_key", "source", "followed_recommendation"]
    list_filter = ["source"]


admin.site.register(Entity)
admin.site.register(Outcome)
