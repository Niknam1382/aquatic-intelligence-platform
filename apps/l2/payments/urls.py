from django.urls import path

from apps.l2.payments import views

app_name = "payments"

urlpatterns = [
    path("payments/callback/<str:provider>/<uuid:intent_public_id>/", views.callback, name="callback"),
    path("payments/test-gateway/<str:authority>/", views.test_gateway, name="test_gateway"),
]
