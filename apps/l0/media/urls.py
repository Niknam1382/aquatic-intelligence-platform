from django.urls import path

from apps.l0.media import views

app_name = "media"

urlpatterns = [
    path("assets/<uuid:public_id>/", views.serve_asset, name="asset"),
]
