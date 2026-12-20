from django.urls import path, re_path

from apps.l4.accounting import views

app_name = "accounting"

urlpatterns = [
    re_path(r"^(?P<language>[a-z]{2})/manage/accounting/$", views.dashboard, name="dashboard"),
    re_path(r"^(?P<language>[a-z]{2})/manage/accounting/accounts/$", views.accounts, name="accounts"),
    re_path(r"^(?P<language>[a-z]{2})/manage/accounting/expenses/$", views.expenses, name="expenses"),
    re_path(r"^(?P<language>[a-z]{2})/manage/accounting/invoices/$", views.invoices, name="invoices"),
    re_path(r"^(?P<language>[a-z]{2})/manage/accounting/entries/$", views.entries, name="entries"),
    path(
        "<str:language>/manage/accounting/entries/<uuid:entry_id>/",
        views.entry_detail,
        name="entry_detail",
    ),
    re_path(r"^(?P<language>[a-z]{2})/manage/accounting/issues/$", views.issues, name="issues"),
    re_path(r"^(?P<language>[a-z]{2})/manage/accounting/snapshots/$", views.snapshots, name="snapshots"),
]
