from django.urls import re_path

from apps.l3.seo import views

app_name = "seo"

urlpatterns = [
    re_path(r"^(?P<language>[a-z]{2})/growth/$", views.growth_dashboard, name="growth"),
]
