from rest_framework.routers import DefaultRouter

from .views import EventLogViewset, TelemetryDataViewset

router = DefaultRouter()
router.register(r"TelemetryData", TelemetryDataViewset, basename="telemetry-data")
router.register(r"EventLog", EventLogViewset, basename="eventlog")

urlpatterns = router.urls
