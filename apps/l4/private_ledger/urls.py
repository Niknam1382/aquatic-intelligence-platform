from django.urls import path

from apps.l4.private_ledger import views

app_name = "private_ledger"

urlpatterns = [
    path("owner/ledger/", views.status, name="status"),
    path("owner/ledger/reauth/", views.reauth, name="reauth"),
]
