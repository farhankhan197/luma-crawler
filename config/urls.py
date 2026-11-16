from django.contrib import admin
from django.urls import include, path

from accounts_access import mark_admin_url_policies

admin_urls = admin.site.get_urls()
mark_admin_url_policies(admin_urls)

urlpatterns = [
    path("", include("accounts.urls")),
    path("django-admin/", include((admin_urls, "admin"), namespace=admin.site.name)),
]
