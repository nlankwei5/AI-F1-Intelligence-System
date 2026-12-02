from django.contrib import admin

from .models import Briefing


@admin.register(Briefing)
class BriefingAdmin(admin.ModelAdmin):
    list_display = ["session", "kind", "status", "model", "created_at"]
    list_filter = ["kind", "status"]
