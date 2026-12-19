from django.urls import path, re_path

from apps.l2.knowledge import views

app_name = "knowledge"

urlpatterns = [
    re_path(r"^(?P<language>[a-z]{2})/knowledge/$", views.knowledge_index, name="index"),
    path("<str:language>/knowledge/<slug:slug>/", views.knowledge_detail, name="detail"),
    re_path(r"^(?P<language>[a-z]{2})/manage/knowledge/$", views.manage_list, name="manage_list"),
    re_path(
        r"^(?P<language>[a-z]{2})/manage/knowledge/(?P<article_id>[0-9a-fA-F-]{36})/$",
        views.manage_detail,
        name="manage_detail",
    ),
]
