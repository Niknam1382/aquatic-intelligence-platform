from django.urls import re_path

from apps.l3.compatibility import views

app_name = "compatibility"

urlpatterns = [
    re_path(r"^(?P<language>[a-z]{2})/compatibility/$", views.compatibility_checker, name="checker"),
    re_path(
        r"^(?P<language>[a-z]{2})/manage/compatibility/$",
        views.manage_rules,
        name="manage_rules",
    ),
]
