from django.urls import path, re_path

from apps.l2.livestock import views

app_name = "livestock"

urlpatterns = [
    path("<str:language>/passport/<uuid:publication_id>/", views.passport_public, name="passport_public"),
    path(
        "<str:language>/passport/<uuid:publication_id>/media/<uuid:asset_id>/",
        views.passport_media,
        name="passport_media",
    ),
    re_path(r"^(?P<language>[a-z]{2})/manage/livestock/$", views.manage_list, name="manage_list"),
    path(
        "<str:language>/manage/livestock/<uuid:batch_id>/",
        views.manage_batch_detail,
        name="manage_batch_detail",
    ),
]
