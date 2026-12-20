from django.urls import path, re_path

from apps.l3.support import views

app_name = "support"

urlpatterns = [
    re_path(r"^(?P<language>[a-z]{2})/support/$", views.support_home, name="home"),
    re_path(r"^(?P<language>[a-z]{2})/support/claims/new/$", views.claim_new, name="claim_new"),
    path("<str:language>/support/claims/<uuid:claim_id>/", views.claim_detail, name="claim_detail"),
    path(
        "<str:language>/support/claims/<uuid:claim_id>/evidence/<uuid:evidence_id>/",
        views.claim_evidence,
        name="claim_evidence",
    ),
    re_path(r"^(?P<language>[a-z]{2})/manage/support/$", views.manage_claims, name="manage_claims"),
    path(
        "<str:language>/manage/support/claims/<uuid:claim_id>/",
        views.manage_claim_detail,
        name="manage_claim_detail",
    ),
]
