from django.urls import path, re_path

from apps.l4.reporting import views

app_name = "reporting"

urlpatterns = [
    re_path(r"^(?P<language>[a-z]{2})/manage/reports/$", views.dashboard, name="dashboard"),
    re_path(r"^(?P<language>[a-z]{2})/manage/reports/build/$", views.build, name="build"),
    re_path(r"^(?P<language>[a-z]{2})/manage/reports/export/$", views.export, name="export"),
    re_path(r"^(?P<language>[a-z]{2})/manage/reports/saved/$", views.saved, name="saved"),
    path(
        "<str:language>/manage/reports/saved/<uuid:saved_id>/",
        views.saved_detail,
        name="saved_detail",
    ),
    re_path(r"^(?P<language>[a-z]{2})/manage/reports/scenario/$", views.scenario, name="scenario"),
    re_path(r"^(?P<language>[a-z]{2})/manage/reports/snapshots/$", views.snapshots, name="snapshots"),
    re_path(r"^(?P<language>[a-z]{2})/manage/reports/widgets/$", views.widgets, name="widgets"),
]
