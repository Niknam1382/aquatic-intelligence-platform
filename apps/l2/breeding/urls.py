from django.urls import path, re_path

from apps.l2.breeding import views

app_name = "breeding"

urlpatterns = [
    re_path(r"^(?P<language>[a-z]{2})/manage/breeding/$", views.manage_list, name="manage_list"),
    path(
        "<str:language>/manage/breeding/batch/<uuid:batch_id>/",
        views.manage_batch_detail,
        name="manage_batch_detail",
    ),
]
