from django.db import models
import uuid 



class TelemetryData(models.Model):
    driver_name = models.CharField(max_length=100)
    team = models.CharField(max_length=50)
    circuit_name = models.CharField(max_length=100)
    lap = models.IntegerField(default=0)
    speed = models.FloatField()
    throttle = models.FloatField()
    brake = models.FloatField()
    gear = models.IntegerField(default=0)
    rpm = models.IntegerField(default=0)
    drs = models.BooleanField(default=False)
    tyre = models.CharField(max_length=50, null=True)
    weather = models.FloatField(default=0, null=True)
    time = models.DateTimeField(auto_now_add=True)
    session_type = models.CharField(max_length=100, blank=True,  null =True)
    session_id = models.CharField(max_length=100, blank=True, null=True)
    # position on the (rotated) circuit map and distance into the lap, metres
    x = models.FloatField(null=True, blank=True)
    y = models.FloatField(null=True, blank=True)
    distance = models.FloatField(null=True, blank=True)


    def __str__(self):
        return f"{self.driver_name}: {self.circuit_name} - {self.lap}"

    class Meta:
        indexes = [      
            models.Index(fields=["driver_name"]),       
            models.Index(fields=["team"]),       
            models.Index(fields=["circuit_name"]),       
            models.Index(fields=["session_id", "driver_name", "lap"]),
        ]



class EventLog(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    telemetry = models.ForeignKey(TelemetryData, on_delete=models.CASCADE, null=True, blank=True)
    event_type = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    created_at =  models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.id}"
    class Meta:
        ordering = ["-created_at"]