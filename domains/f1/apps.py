from django.apps import AppConfig


class F1Config(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "domains.f1"
    label = "f1"
    verbose_name = "F1 domain pack"

    def ready(self):
        from engine.packs import register

        from .pack import F1Pack

        register(F1Pack())
