from django.contrib.admin import AdminSite


class SuperuserAdminSite(AdminSite):
    """Keep the built-in developer admin outside the platform role system."""

    site_header = "Luma developer administration"

    def has_permission(self, request):
        user = request.user
        return user.is_active and user.is_superuser
