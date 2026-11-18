from django.urls import path

from accounts import views
from accounts import scraper_views
from accounts import scraper_control_views
from accounts import scraper_proxy_views
from accounts import data_views
from accounts import quality_views
from accounts import routing_views

app_name = "accounts"

urlpatterns = [
    path("", views.home, name="home"),
    path("accounts/login/", views.sign_in, name="login"),
    path("accounts/2fa/challenge/", views.totp_challenge, name="totp_challenge"),
    path("accounts/invite/", views.accept_invite, name="accept_invite"),
    path("accounts/logout/", views.sign_out, name="logout"),
    path("accounts/2fa/setup/", views.totp_setup, name="totp_setup"),
    path("admin/users/", views.users, name="users"),
    path("admin/users/<int:user_id>/deactivate/", views.deactivate_user, name="deactivate_user"),
    path("admin/users/<int:user_id>/reset-2fa/", views.reset_user_2fa, name="reset_user_2fa"),
    path("admin/invitations/<int:invitation_id>/revoke/", views.revoke_user_invitation, name="revoke_invitation"),
    path("admin/audit/", views.audit_log, name="audit_log"),
    path("account/", views.my_account, name="my_account"),
    path("scraper/runs/", scraper_views.runs, name="runs"),
    path("scraper/runs/<int:run_id>/", scraper_views.run_detail, name="run_detail"),
    path("scraper/runs/<int:run_id>/progress/", scraper_control_views.run_progress, name="run_progress"),
    path("scraper/schedules/", scraper_control_views.schedules, name="schedules"),
    path("scraper/schedules/<int:schedule_id>/toggle/", scraper_control_views.toggle_schedule, name="toggle_schedule"),
    path("scraper/scope/", scraper_control_views.crawl_scope, name="crawl_scope"),
    path("scraper/rate/", scraper_control_views.request_rate, name="request_rate"),
    path("scraper/submit/", scraper_control_views.submit_urls, name="submit_urls"),
    path("scraper/queue/", scraper_control_views.queue, name="queue"),
    path("scraper/proxies/", scraper_proxy_views.proxies, name="proxies"),
    path("events/", data_views.events, name="events"),
    path("events/<int:event_id>/", data_views.event_detail, name="event_detail"),
    path("hosts/", data_views.hosts, name="hosts"),
    path("hosts/<int:host_id>/", data_views.host_detail, name="host_detail"),
    path("hosts/<int:host_id>/resweep/", data_views.resweep_host, name="resweep_host"),
    path("scraper/quality/", quality_views.quality, name="quality"),
    path("scraper/quality/<str:action>/run/", quality_views.run_fix, name="quality_fix"),
    path("routing/categories/", routing_views.categories, name="routing_categories"),
    path("routing/review/", routing_views.needs_review, name="needs_review"),
    path("routing/rules/", routing_views.routing_rules, name="routing_rules"),
    path("routing/templates/", routing_views.templates, name="routing_templates"),
    path("routing/blocklists/", routing_views.blocklists, name="blocklists"),
]
