from django.urls import path

from apps.l0.observability import views

app_name = "observability"

urlpatterns = [
    path("healthz", views.healthz, name="healthz"),
    path("readyz", views.readyz, name="readyz"),
    path("operations/status/", views.operations_status, name="operations_status"),
]
