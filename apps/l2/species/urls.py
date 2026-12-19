from django.urls import path, re_path

from apps.l2.species import views

app_name = "species"

urlpatterns = [
    re_path(r"^(?P<language>[a-z]{2})/species/$", views.species_list, name="list"),
    path("<str:language>/species/<slug:slug>/", views.species_detail, name="detail"),
    re_path(r"^(?P<language>[a-z]{2})/manage/species/$", views.manage_list, name="manage_list"),
    re_path(
        r"^(?P<language>[a-z]{2})/manage/species/(?P<profile_id>[0-9a-fA-F-]{36})/$",
        views.manage_detail,
        name="manage_detail",
    ),
]
