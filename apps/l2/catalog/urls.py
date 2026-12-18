from django.urls import path, re_path

from apps.l2.catalog import views

app_name = "catalog"

urlpatterns = [
    re_path(r"^(?P<language>[a-z]{2})/catalog/$", views.catalog_index, name="index"),
    path(
        "<str:language>/catalog/category/<slug:slug>/",
        views.category_detail,
        name="category",
    ),
    path(
        "<str:language>/catalog/product/<slug:slug>/",
        views.product_detail,
        name="product",
    ),
]
