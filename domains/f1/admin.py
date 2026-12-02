from django.contrib import admin

from .models import GhostLap, LapRecord


@admin.register(LapRecord)
class LapRecordAdmin(admin.ModelAdmin):
    list_display = ["session", "lap", "driver", "position", "lap_time", "compound", "tyre_age", "pit_in"]
    list_filter = ["compound", "pit_in"]
    search_fields = ["driver"]


@admin.register(GhostLap)
class GhostLapAdmin(admin.ModelAdmin):
    list_display = ["session", "lap", "driver", "position", "real_position", "lap_time", "compound", "control"]
