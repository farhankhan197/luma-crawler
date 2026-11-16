"""
lumacrawl/admin.py
------------------
Django admin registrations for all models.
"""
from django.contrib import admin
from .models import (
    Host, Event, EventHost, EventSnapshot,
    CrawlTarget, Proxy, CrawlRun, SchemaObservation,
    InstagramPost,
)


@admin.register(Host)
class HostAdmin(admin.ModelAdmin):
    list_display = ["luma_id", "kind", "name", "slug", "excluded", "yield_score", "last_crawled_at"]
    list_filter = ["kind", "excluded"]
    search_fields = ["name", "slug", "luma_id"]
    readonly_fields = ["first_seen_at", "last_crawled_at", "yield_score", "raw_json"]
    list_per_page = 50


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ["luma_id", "name", "city", "start_at", "is_free", "is_sold_out", "is_removed", "last_seen_at"]
    list_filter = ["is_free", "is_sold_out", "is_removed", "visibility", "city", "country"]
    search_fields = ["name", "slug", "luma_id", "city"]
    readonly_fields = ["content_hash", "first_seen_at", "last_seen_at", "raw_json"]
    date_hierarchy = "start_at"
    list_per_page = 50


@admin.register(EventHost)
class EventHostAdmin(admin.ModelAdmin):
    list_display = ["event", "host", "role"]
    list_filter = ["role"]
    search_fields = ["event__name", "host__name"]


@admin.register(EventSnapshot)
class EventSnapshotAdmin(admin.ModelAdmin):
    list_display = ["event", "content_hash", "captured_at"]
    readonly_fields = ["event", "content_hash", "raw_json", "captured_at"]
    list_filter = ["captured_at"]
    date_hierarchy = "captured_at"


@admin.register(CrawlTarget)
class CrawlTargetAdmin(admin.ModelAdmin):
    list_display = ["url", "kind", "status", "priority", "depth", "attempts", "last_status_code", "last_crawled_at"]
    list_filter = ["status", "kind"]
    search_fields = ["url", "luma_id"]
    readonly_fields = ["discovered_from", "last_crawled_at"]
    list_per_page = 100

    # CrawlTarget is read-mostly — disable add/delete from admin
    def has_add_permission(self, request):
        return False


@admin.register(Proxy)
class ProxyAdmin(admin.ModelAdmin):
    list_display = ["host", "port", "protocol", "country", "anonymity", "score", "active", "cooldown_until"]
    list_filter = ["protocol", "anonymity", "active", "country"]
    search_fields = ["host"]
    readonly_fields = ["success_count", "fail_count", "consecutive_failures", "last_used_at"]

    # Proxy list is read-mostly
    def has_add_permission(self, request):
        return False


@admin.register(CrawlRun)
class CrawlRunAdmin(admin.ModelAdmin):
    list_display = ["id", "started_at", "finished_at", "get_pages_fetched"]
    readonly_fields = ["started_at", "finished_at", "stats"]

    @admin.display(description="Pages Fetched")
    def get_pages_fetched(self, obj):
        return obj.stats.get("pages_fetched", 0)


@admin.register(SchemaObservation)
class SchemaObservationAdmin(admin.ModelAdmin):
    list_display = ["page_kind", "path", "count", "first_seen_at", "last_seen_at"]
    list_filter = ["page_kind"]
    search_fields = ["path"]
    readonly_fields = ["first_seen_at", "last_seen_at"]


@admin.register(InstagramPost)
class InstagramPostAdmin(admin.ModelAdmin):
    list_display = ["event", "scheduled_at", "status", "instagram_media_id"]
    list_filter = ["status", "scheduled_at"]
    search_fields = ["event__name", "event__city", "last_error"]
    readonly_fields = ["created_at", "updated_at", "instagram_media_id"]
