"""Single source of truth for the platform role matrix."""

from accounts.models import PageMembership

ROLE_ADMIN = "Admin"
ROLE_SCRAPER_OPERATOR = "Scraper Operator"

# True means global access; own_pages and invite_own_pages require a matching
# page membership. This structure mirrors the platform plan's capability table.
PERMISSION_TABLE = {
    "manage_users": {"Admin": True, "Scraper Operator": False, "Page Manager": "invite_own_pages", "Approver": False, "Editor": False, "Viewer": False},
    "connect_account": {"Admin": True, "Scraper Operator": False, "Page Manager": "own_pages", "Approver": False, "Editor": False, "Viewer": False},
    "run_scraper": {"Admin": True, "Scraper Operator": True, "Page Manager": False, "Approver": False, "Editor": False, "Viewer": False},
    "manage_schedules": {"Admin": True, "Scraper Operator": True, "Page Manager": False, "Approver": False, "Editor": False, "Viewer": False},
    "manage_crawl_scope": {"Admin": True, "Scraper Operator": True, "Page Manager": False, "Approver": False, "Editor": False, "Viewer": False},
    "manage_request_rate": {"Admin": True, "Scraper Operator": False, "Page Manager": False, "Approver": False, "Editor": False, "Viewer": False},
    "manage_queue": {"Admin": True, "Scraper Operator": True, "Page Manager": False, "Approver": False, "Editor": False, "Viewer": False},
    "manage_proxies": {"Admin": True, "Scraper Operator": False, "Page Manager": False, "Approver": False, "Editor": False, "Viewer": False},
    "submit_missed_urls": {"Admin": True, "Scraper Operator": True, "Page Manager": True, "Approver": False, "Editor": False, "Viewer": False},
    "browse_events_hosts": {"Admin": True, "Scraper Operator": True, "Page Manager": True, "Approver": True, "Editor": True, "Viewer": True},
    "edit_routing": {"Admin": True, "Scraper Operator": False, "Page Manager": "own_pages", "Approver": False, "Editor": False, "Viewer": False},
    "edit_drafts": {"Admin": True, "Scraper Operator": False, "Page Manager": "own_pages", "Approver": "own_pages", "Editor": "own_pages", "Viewer": False},
    "approve_posts": {"Admin": True, "Scraper Operator": False, "Page Manager": "own_pages", "Approver": "own_pages", "Editor": False, "Viewer": False},
    "manage_scheduled_posts": {"Admin": True, "Scraper Operator": False, "Page Manager": "own_pages", "Approver": "own_pages", "Editor": False, "Viewer": False},
    "opt_out_hosts": {"Admin": True, "Scraper Operator": True, "Page Manager": "own_pages", "Approver": False, "Editor": False, "Viewer": False},
    "view_analytics": {"Admin": True, "Scraper Operator": True, "Page Manager": "own_pages", "Approver": "own_pages", "Editor": "own_pages", "Viewer": "own_pages"},
    "view_audit_log": {"Admin": True, "Scraper Operator": False, "Page Manager": "own_pages", "Approver": False, "Editor": False, "Viewer": False},
    "manage_system": {"Admin": True, "Scraper Operator": False, "Page Manager": False, "Approver": False, "Editor": False, "Viewer": False},
    "manage_categories": {"Admin": True, "Scraper Operator": False, "Page Manager": False, "Approver": False, "Editor": False, "Viewer": False},
    "review_events": {"Admin": True, "Scraper Operator": False, "Page Manager": "own_pages", "Approver": "own_pages", "Editor": "own_pages", "Viewer": False},
    "manage_routing_rules": {"Admin": True, "Scraper Operator": False, "Page Manager": "own_pages", "Approver": False, "Editor": False, "Viewer": False},
    "manage_templates": {"Admin": True, "Scraper Operator": False, "Page Manager": "own_pages", "Approver": False, "Editor": False, "Viewer": False},
    "manage_blocklists": {"Admin": True, "Scraper Operator": True, "Page Manager": "own_pages", "Approver": False, "Editor": False, "Viewer": False},
}
ACTIONS = tuple(PERMISSION_TABLE)


def can(user, action, page=None):
    """Return whether a user may perform an action, optionally on one page."""
    if not getattr(user, "is_authenticated", False) or not getattr(user, "is_active", False):
        return False
    grants = PERMISSION_TABLE.get(action)
    if grants is None:
        return False
    if user.groups.filter(name=ROLE_ADMIN).exists():
        return grants[ROLE_ADMIN] is True
    if user.groups.filter(name=ROLE_SCRAPER_OPERATOR).exists() and grants[ROLE_SCRAPER_OPERATOR] is True:
        return True
    page_role_map = {
        PageMembership.ROLE_PAGE_MANAGER: "Page Manager",
        PageMembership.ROLE_APPROVER: "Approver",
        PageMembership.ROLE_EDITOR: "Editor",
        PageMembership.ROLE_VIEWER: "Viewer",
    }
    memberships = PageMembership.objects.filter(user=user)
    if page is not None:
        memberships = memberships.filter(page=page)
    for membership in memberships:
        role = page_role_map[membership.role]
        grant = grants[role]
        if grant == "own_pages" or (grant == "invite_own_pages" and action == "manage_users"):
            return True
        # A platform-plan "Yes" for a page role is available when the user
        # has at least one applicable membership; callers still scope records.
        if grant is True:
            return True
    return False
