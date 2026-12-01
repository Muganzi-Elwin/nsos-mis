from django.apps import AppConfig
from django.db.models.signals import post_migrate


class MisConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "mis"

    def ready(self):
        from .roles import provision_roles
        post_migrate.connect(provision_roles, sender=self, dispatch_uid="mis.provision_roles")
