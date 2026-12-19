from django.urls import path, re_path

from apps.l3.aquariums import views

app_name = "aquariums"

urlpatterns = [
    re_path(r"^(?P<language>[a-z]{2})/aquariums/$", views.aquarium_list, name="list"),
    re_path(r"^(?P<language>[a-z]{2})/aquariums/new/$", views.aquarium_create, name="create"),
    path("<str:language>/aquariums/<uuid:profile_id>/", views.aquarium_detail, name="detail"),
    path("<str:language>/aquariums/<uuid:profile_id>/edit/", views.aquarium_edit, name="edit"),
]
