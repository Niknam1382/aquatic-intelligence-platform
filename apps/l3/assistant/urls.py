from django.urls import re_path

from apps.l3.assistant import views

app_name = "assistant"

urlpatterns = [
    re_path(r"^(?P<language>[a-z]{2})/assistant/$", views.assistant_home, name="home"),
    re_path(r"^(?P<language>[a-z]{2})/assistant/claim/$", views.assistant_claim, name="claim"),
    re_path(r"^(?P<language>[a-z]{2})/manage/ai/$", views.assistant_manage, name="manage"),
]
