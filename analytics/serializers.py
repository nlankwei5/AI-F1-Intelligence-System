from rest_framework import serializers

from .models import Briefing


class BriefingSerializer(serializers.ModelSerializer):
    class Meta:
        model = Briefing
        fields = ["id", "kind", "recommendation", "question", "response", "status", "model", "created_at"]


class AskSerializer(serializers.Serializer):
    question = serializers.CharField(max_length=1000)
