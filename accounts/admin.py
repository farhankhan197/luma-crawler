from django.contrib import admin
from django.contrib.auth.models import Group, User
from django.contrib.admin.sites import NotRegistered

from accounts.models import AuditLog, InstagramPage


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "actor", "action", "target_type", "target_id", "page")
    list_filter = ("action", "page")
    readonly_fields = tuple(field.name for field in AuditLog._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_view_permission(self, request, obj=None):
        return request.user.is_active and request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.register(InstagramPage)

# User credentials and role groups are managed through the audited platform UI.
for model in (User, Group):
    try:
        admin.site.unregister(model)
    except NotRegistered:
        pass
