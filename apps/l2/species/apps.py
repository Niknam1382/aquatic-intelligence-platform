from django.apps import AppConfig


class SpeciesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.l2.species"
    label = "species"
    verbose_name = "Species Profiles"
