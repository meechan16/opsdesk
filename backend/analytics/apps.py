from django.apps import AppConfig


class AnalyticsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "analytics"

    def ready(self):
        from django.db.models.signals import post_save

        from audit.models import ActivityLog

        from .cache import bump

        post_save.connect(lambda **kw: bump(), sender=ActivityLog, weak=False, dispatch_uid="metrics-bump")
