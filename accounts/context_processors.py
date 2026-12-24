from accounts.permissions import can


def platform_flags(request):
    user = getattr(request, "user", None)
    is_admin = bool(user and user.is_authenticated and user.groups.filter(name="Admin").exists())
    if not user or not user.is_authenticated:
        return {
            "is_platform_admin": False,
            "can_view_audit_log": False,
            "can_view_scraper": False,
            "can_manage_schedules": False,
            "can_manage_crawl_scope": False,
            "can_manage_queue": False,
            "can_submit_missed_urls": False,
            "can_manage_request_rate": False,
            "can_manage_proxies": False,
            "can_browse_events_hosts": False,
            "can_manage_categories": False,
            "can_review_events": False,
            "can_manage_routing_rules": False,
            "can_manage_templates": False,
            "can_manage_blocklists": False,
            "can_approve_posts": False,
            "can_edit_drafts": False,
            "switcher_pages": [],
            "selected_page": None,
            "is_all_pages": False,
            "active_crawl_run": None,
            "active_pending_count": None,
        }
    from lumacrawl.models import CrawlRun, CrawlTarget

    active_run = (
        CrawlRun.objects.filter(status=CrawlRun.STATUS_RUNNING)
        .order_by("-started_at")
        .only("id", "scope", "started_at")
        .first()
    )
    active_pending_count = (
        CrawlTarget.objects.filter(status=CrawlTarget.STATUS_PENDING).count()
        if active_run
        else None
    )
    pages = user.page_memberships.select_related("page").values_list("page__slug", "page__name", "page__status")
    if is_admin:
        from accounts.models import InstagramPage

        pages = InstagramPage.objects.order_by("name").values_list("slug", "name", "status")
    page_options = list(pages)
    selected = next((page for page in page_options if page[0] == request.GET.get("page")), None)
    return {
        "is_platform_admin": is_admin,
        "can_view_audit_log": can(user, "view_audit_log"),
        "can_view_scraper": can(user, "run_scraper"),
        "can_manage_schedules": can(user, "manage_schedules"),
        "can_manage_crawl_scope": can(user, "manage_crawl_scope"),
        "can_manage_queue": can(user, "manage_queue"),
        "can_submit_missed_urls": can(user, "submit_missed_urls"),
        "can_manage_request_rate": can(user, "manage_request_rate"),
        "can_manage_proxies": can(user, "manage_proxies"),
        "can_browse_events_hosts": can(user, "browse_events_hosts"),
        "can_manage_categories": can(user, "manage_categories"),
        "can_review_events": can(user, "review_events"),
        "can_manage_routing_rules": can(user, "manage_routing_rules"),
        "can_manage_templates": can(user, "manage_templates"),
        "can_manage_blocklists": can(user, "manage_blocklists"),
        "can_approve_posts": can(user, "approve_posts"),
        "can_edit_drafts": can(user, "edit_drafts"),
        "switcher_pages": page_options,
        "selected_page": selected,
        "is_all_pages": is_admin and not request.GET.get("page"),
        "active_crawl_run": active_run,
        "active_pending_count": active_pending_count,
    }
