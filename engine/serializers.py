from rest_framework import serializers

from .models import Decision, Entity, Event, Outcome, Recommendation, Session


class EntitySerializer(serializers.ModelSerializer):
    class Meta:
        model = Entity
        fields = ["key", "label", "controlled", "meta"]


class EventSerializer(serializers.ModelSerializer):
    entity = serializers.CharField(source="entity.key", default=None, read_only=True)

    class Meta:
        model = Event
        fields = ["id", "step", "entity", "kind", "severity", "title", "detail", "payload", "created_at"]


class RecommendationSerializer(serializers.ModelSerializer):
    entity = serializers.CharField(source="entity.key", read_only=True)
    briefing = serializers.SerializerMethodField()

    class Meta:
        model = Recommendation
        fields = [
            "id", "step", "expires_step", "entity", "kind", "title", "summary", "options",
            "recommended_key", "confidence", "status", "briefing", "created_at",
        ]

    def get_briefing(self, obj):
        b = getattr(obj, "briefing", None)
        return {"text": b.response, "status": b.status, "model": b.model} if b else None


class OutcomeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Outcome
        fields = ["evaluated_step", "actual", "within_prediction", "summary"]


class DecisionSerializer(serializers.ModelSerializer):
    entity = serializers.CharField(source="entity.key", read_only=True)
    recommendation = serializers.UUIDField(source="recommendation_id", read_only=True)
    outcome = OutcomeSerializer(read_only=True)

    class Meta:
        model = Decision
        fields = [
            "id", "step", "entity", "recommendation", "option_key", "action", "source",
            "followed_recommendation", "predicted", "applied_step", "outcome", "created_at",
        ]


class SessionSerializer(serializers.ModelSerializer):
    entities = EntitySerializer(many=True, read_only=True)

    class Meta:
        model = Session
        fields = [
            "id", "domain", "title", "config", "status", "speed", "pause_on_decision",
            "current_step", "total_steps", "meta", "snapshot", "error", "entities",
            "created_at", "started_at", "finished_at",
        ]
        read_only_fields = [f for f in fields if f not in ("domain", "config", "speed", "pause_on_decision")]


class SessionListSerializer(serializers.ModelSerializer):
    class Meta:
        model = Session
        fields = ["id", "domain", "title", "config", "status", "current_step", "total_steps", "created_at"]


class ControlSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["pause", "resume", "speed", "stop", "pause_on_decision"])
    speed = serializers.FloatField(required=False, min_value=0.1, max_value=200)
    enabled = serializers.BooleanField(required=False)


class DecideSerializer(serializers.Serializer):
    recommendation = serializers.UUIDField(required=False)
    option_key = serializers.CharField(required=False)
    entity = serializers.CharField(required=False)
    action = serializers.DictField(required=False)

    def validate(self, data):
        if data.get("recommendation") and data.get("option_key"):
            return data
        if data.get("entity") and data.get("action"):
            return data
        raise serializers.ValidationError("Send either {recommendation, option_key} or {entity, action}.")
