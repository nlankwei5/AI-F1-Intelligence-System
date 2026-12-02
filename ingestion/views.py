from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets
from rest_framework.filters import OrderingFilter, SearchFilter

from .models import EventLog, TelemetryData
from .serializers import EventLogSerializer, TelemetryDataSerializer


class TelemetryDataViewset(viewsets.ReadOnlyModelViewSet):
    """Car telemetry samples (the 'engineering' channel). Filter with ?session_id=&driver_name=&lap=."""

    queryset = TelemetryData.objects.all().order_by('-time', '-id')
    serializer_class = TelemetryDataSerializer
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['session_id', 'driver_name', 'lap']
    search_fields = ['driver_name', 'team', 'circuit_name']
    ordering_fields = ['time', 'lap', 'speed', 'distance']


class EventLogViewset(viewsets.ModelViewSet):
    queryset = EventLog.objects.all()
    serializer_class = EventLogSerializer
    lookup_field = 'id'
