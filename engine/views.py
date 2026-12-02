from django.shortcuts import get_object_or_404
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action, api_view
from rest_framework.response import Response

from . import services
from .models import Decision, Event, Recommendation, Session
from .packs import all_packs
from .serializers import (
    ControlSerializer, DecideSerializer, DecisionSerializer, EventSerializer,
    RecommendationSerializer, SessionListSerializer, SessionSerializer,
)


@api_view(["GET"])
def domains(request):
    return Response([{"name": name, "channels": pack.channels} for name, pack in all_packs().items()])


class SessionViewSet(mixins.CreateModelMixin, mixins.RetrieveModelMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    """
    POST   /sessions/                    {domain, config, speed?, pause_on_decision?}
    GET    /sessions/{id}/               state, snapshot, entities
    POST   /sessions/{id}/control/       {action: pause|resume|speed|stop|pause_on_decision, speed?, enabled?}
    POST   /sessions/{id}/decide/        {recommendation, option_key} or {entity, action}
    GET    /sessions/{id}/events/        ?since=<step>
    GET    /sessions/{id}/recommendations/  ?status=pending
    GET    /sessions/{id}/decisions/
    GET    /sessions/{id}/debrief/
    """

    queryset = Session.objects.all().prefetch_related("entities")
    filterset_fields = ["domain", "status"]

    def get_serializer_class(self):
        return SessionListSerializer if self.action == "list" else SessionSerializer

    def create(self, request, *args, **kwargs):
        data = request.data
        try:
            session = services.create_session(
                data.get("domain", "f1"), data.get("config") or {},
                speed=float(data.get("speed", 10)), pause_on_decision=bool(data.get("pause_on_decision", True)),
            )
        except (ValueError, TypeError) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(SessionSerializer(session).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def control(self, request, pk=None):
        session = self.get_object()
        ser = ControlSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        try:
            session = services.control(session, **ser.validated_data)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        return Response(services.status_payload(session))

    @action(detail=True, methods=["post"])
    def decide(self, request, pk=None):
        session = self.get_object()
        ser = DecideSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        try:
            if data.get("recommendation"):
                decision = services.decide(session, data["recommendation"], data["option_key"])
            else:
                decision = services.act(session, data["entity"], data["action"])
        except (ValueError, Recommendation.DoesNotExist) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        except Exception as exc:  # Entity.DoesNotExist and friends
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(DecisionSerializer(decision).data, status=status.HTTP_201_CREATED)

    @action(detail=True)
    def events(self, request, pk=None):
        qs = Event.objects.filter(session_id=pk).select_related("entity")
        if since := request.query_params.get("since"):
            qs = qs.filter(step__gte=int(since))
        return Response(EventSerializer(qs[:300], many=True).data)

    @action(detail=True)
    def recommendations(self, request, pk=None):
        qs = Recommendation.objects.filter(session_id=pk).select_related("entity", "briefing")
        if st := request.query_params.get("status"):
            qs = qs.filter(status=st)
        return Response(RecommendationSerializer(qs, many=True).data)

    @action(detail=True)
    def decisions(self, request, pk=None):
        qs = Decision.objects.filter(session_id=pk).select_related("entity", "outcome")
        return Response(DecisionSerializer(qs, many=True).data)

    @action(detail=True)
    def debrief(self, request, pk=None):
        session = get_object_or_404(Session, pk=pk)
        if session.status != Session.Status.FINISHED:
            return Response({"detail": "Debrief is available when the session finishes."}, status=status.HTTP_409_CONFLICT)
        decisions = Decision.objects.filter(session=session).select_related("entity", "outcome")
        return Response({**session.meta.get("debrief", {}), "decisions": DecisionSerializer(decisions, many=True).data})
