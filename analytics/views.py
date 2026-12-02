from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from engine.models import Session

from .models import Briefing
from .serializers import AskSerializer, BriefingSerializer
from .services import answer


@api_view(["GET", "POST"])
def ask(request, session_id):
    """GET: chat history. POST {question}: ask the AI strategist about the current state."""
    session = get_object_or_404(Session, id=session_id)
    if request.method == "GET":
        qs = Briefing.objects.filter(session=session, kind=Briefing.Kind.CHAT)
        return Response(BriefingSerializer(qs, many=True).data)
    ser = AskSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    text, st, model = answer(session, ser.validated_data["question"])
    briefing = Briefing.objects.create(
        session=session, kind=Briefing.Kind.CHAT, question=ser.validated_data["question"],
        response=text, status=st, model=model,
    )
    return Response(BriefingSerializer(briefing).data, status=status.HTTP_201_CREATED)
