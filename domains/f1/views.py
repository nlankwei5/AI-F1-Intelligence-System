from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from . import catalog
from .models import GhostLap


@api_view(["GET"])
def seasons(request):
    return Response(catalog.seasons())


@api_view(["GET"])
def races(request):
    try:
        year = int(request.query_params["year"])
        return Response(catalog.races(year))
    except (KeyError, ValueError):
        return Response({"detail": "year is required"}, status=status.HTTP_400_BAD_REQUEST)
    except Exception as exc:
        return Response({"detail": f"Could not load the schedule: {exc}"}, status=status.HTTP_502_BAD_GATEWAY)


@api_view(["GET"])
def teams(request):
    try:
        year, rnd = int(request.query_params["year"]), int(request.query_params["round"])
    except (KeyError, ValueError):
        return Response({"detail": "year and round are required"}, status=status.HTTP_400_BAD_REQUEST)
    try:
        return Response(catalog.teams(year, rnd))
    except Exception as exc:
        return Response({"detail": f"Could not load the race: {exc}"}, status=status.HTTP_502_BAD_GATEWAY)


@api_view(["GET"])
def laps(request, session_id):
    """Lap-by-lap history of your cars (simulated) alongside the real ones."""
    out = {}
    for row in GhostLap.objects.filter(session_id=session_id).order_by("lap").values(
        "driver", "lap", "lap_time", "position", "real_position", "real_lap_time", "compound",
        "real_compound", "tyre_age", "pitted", "real_pitted", "pace_mode", "control", "track", "gap_ahead",
    ):
        out.setdefault(row.pop("driver"), []).append(row)
    return Response(out)
