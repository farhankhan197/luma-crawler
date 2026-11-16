from accounts.permissions import can


def platform_flags(request):
    user = getattr(request, "user", None)
    is_admin = bool(user and user.is_authenticated and user.groups.filter(name="Admin").exists())
    if not user or not user.is_authenticated:
        return {
            "is_platform_admin": False,
            "can_view_audit_log": False,
            "switcher_pages": [],
            "selected_page": None,
            "is_all_pages": False,
        }
    pages = user.page_memberships.select_related("page").values_list("page__slug", "page__name", "page__status")
    if is_admin:
        from accounts.models import InstagramPage

        pages = InstagramPage.objects.order_by("name").values_list("slug", "name", "status")
    page_options = list(pages)
    selected = next((page for page in page_options if page[0] == request.GET.get("page")), None)
    return {
        "is_platform_admin": is_admin,
        "can_view_audit_log": can(user, "view_audit_log"),
        "switcher_pages": page_options,
        "selected_page": selected,
        "is_all_pages": is_admin and not request.GET.get("page"),
    }
