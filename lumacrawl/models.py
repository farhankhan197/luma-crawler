"""
lumacrawl/models.py
-------------------
All eight Django models for the Luma event crawler.
Field list reflects real Luma __NEXT_DATA__ shapes discovered in Step Zero;
raw_json ensures no payload data is lost when typed columns miss something.
"""
import hashlib
import json
from django.db import models
from django.utils import timezone


# ---------------------------------------------------------------------------
# Host  (person or organisation calendar)
# ---------------------------------------------------------------------------
class Host(models.Model):
    KIND_USER = "user"
    KIND_CALENDAR = "calendar"
    KIND_CHOICES = [
        (KIND_USER, "User"),
        (KIND_CALENDAR, "Calendar"),
    ]

    luma_id = models.CharField(max_length=100, unique=True, db_index=True)
    kind = models.CharField(max_length=20, choices=KIND_CHOICES, default=KIND_USER)
    slug = models.CharField(max_length=255, blank=True, db_index=True)
    name = models.CharField(max_length=500, blank=True)
    bio = models.TextField(blank=True)
    avatar_url = models.URLField(max_length=2000, blank=True)
    website = models.URLField(max_length=2000, blank=True)
    social_links = models.JSONField(default=dict, blank=True)
    timezone = models.CharField(max_length=100, blank=True)
    is_verified = models.BooleanField(null=True, blank=True)
    joined_at = models.DateTimeField(null=True, blank=True)
    event_hosted_count = models.IntegerField(null=True, blank=True)
    event_attended_count = models.IntegerField(null=True, blank=True)
    event_together_count = models.IntegerField(null=True, blank=True)
    raw_json = models.JSONField(default=dict)

    # Privacy / exclusion
    excluded = models.BooleanField(
        default=False,
        help_text="Set True to clear profile data and prevent re-collection.",
    )

    # Crawl metadata
    first_seen_at = models.DateTimeField(null=True, blank=True)
    last_crawled_at = models.DateTimeField(null=True, blank=True)

    # Learning: EMA of new events found per host crawl
    yield_score = models.FloatField(
        default=0.5,
        help_text="Exponential moving average of new events per crawl.",
    )

    class Meta:
        verbose_name = "Host"
        verbose_name_plural = "Hosts"
        ordering = ["-yield_score", "-last_crawled_at"]

    def __str__(self):
        return f"{self.name or self.slug} ({self.luma_id})"

    def clear_profile(self):
        """Remove PII fields and mark excluded. Used by exclude_host command."""
        self.name = ""
        self.bio = ""
        self.avatar_url = ""
        self.website = ""
        self.social_links = {}
        self.timezone = ""
        self.is_verified = None
        self.joined_at = None
        self.event_hosted_count = None
        self.event_attended_count = None
        self.event_together_count = None
        self.raw_json = {}
        self.excluded = True
        self.save(
            update_fields=[
                "name", "bio", "avatar_url", "website",
                "social_links", "timezone", "is_verified", "joined_at",
                "event_hosted_count", "event_attended_count", "event_together_count",
                "raw_json", "excluded",
            ]
        )


# ---------------------------------------------------------------------------
# Event
# ---------------------------------------------------------------------------
class Event(models.Model):
    VISIBILITY_PUBLIC = "public"
    VISIBILITY_CHOICES = [
        (VISIBILITY_PUBLIC, "Public"),
        ("unlisted", "Unlisted"),
    ]

    DESCRIPTION_PRESENT = "present"
    DESCRIPTION_BLANK = "blank"
    DESCRIPTION_CONFIRMED_EMPTY = "confirmed_empty"
    DESCRIPTION_STATUS_CHOICES = [
        (DESCRIPTION_PRESENT, "Present"),
        (DESCRIPTION_BLANK, "Blank"),
        (DESCRIPTION_CONFIRMED_EMPTY, "Confirmed empty"),
    ]

    luma_id = models.CharField(max_length=100, unique=True, db_index=True)
    slug = models.CharField(max_length=500, blank=True, db_index=True)
    url = models.URLField(max_length=2000, blank=True)
    name = models.CharField(max_length=1000, blank=True)
    description = models.TextField(blank=True)
    description_status = models.CharField(
        max_length=20,
        choices=DESCRIPTION_STATUS_CHOICES,
        default=DESCRIPTION_BLANK,
        db_index=True,
    )

    # Times — stored in UTC; original timezone name preserved separately
    start_at = models.DateTimeField(null=True, blank=True, db_index=True)
    end_at = models.DateTimeField(null=True, blank=True)
    timezone = models.CharField(
        max_length=100, blank=True,
        help_text="Original IANA timezone name from Luma, e.g. America/New_York",
    )

    # Presentation
    cover_url = models.URLField(max_length=2000, blank=True)
    visibility = models.CharField(max_length=50, blank=True)

    # Location
    location_type = models.CharField(max_length=50, blank=True)
    venue_name = models.CharField(max_length=500, blank=True)
    address = models.TextField(blank=True)
    city = models.CharField(max_length=255, blank=True, db_index=True)
    region = models.CharField(max_length=255, blank=True)
    country = models.CharField(max_length=100, blank=True)
    lat = models.FloatField(null=True, blank=True)
    lng = models.FloatField(null=True, blank=True)
    geocoded_address = models.TextField(blank=True)
    geocoded_venue_name = models.CharField(max_length=500, blank=True)
    geocoding_source = models.CharField(max_length=255, blank=True)
    geocoding_payload = models.JSONField(default=dict, blank=True)
    geocoded_at = models.DateTimeField(null=True, blank=True)
    geocoded_lat = models.FloatField(null=True, blank=True)
    geocoded_lng = models.FloatField(null=True, blank=True)

    # Tickets / pricing
    is_free = models.BooleanField(null=True, blank=True)
    price_min = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    price_max = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    currency = models.CharField(max_length=10, blank=True)
    ticket_types = models.JSONField(default=list)

    # Capacity
    capacity = models.IntegerField(null=True, blank=True)
    is_sold_out = models.BooleanField(null=True, blank=True)
    requires_approval = models.BooleanField(null=True, blank=True)

    # Classification
    categories = models.JSONField(default=list)
    tags = models.JSONField(default=list)

    # Owning calendar (nullable FK to Host where kind=calendar)
    calendar = models.ForeignKey(
        Host, null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name="calendar_events",
    )

    # Raw data + change tracking
    raw_json = models.JSONField(default=dict)
    content_hash = models.CharField(max_length=64, blank=True)
    is_removed = models.BooleanField(default=False)

    # Crawl metadata
    first_seen_at = models.DateTimeField(null=True, blank=True)
    last_seen_at = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        verbose_name = "Event"
        verbose_name_plural = "Events"
        ordering = ["-start_at"]
        indexes = [
            models.Index(fields=["start_at"]),
            models.Index(fields=["city"]),
            models.Index(fields=["calendar"]),
        ]

    def __str__(self):
        return f"{self.name} ({self.luma_id})"

    @staticmethod
    def compute_hash(payload: dict) -> str:
        """SHA-256 of canonically sorted JSON."""
        return hashlib.sha256(
            json.dumps(payload, sort_keys=True, default=str).encode()
        ).hexdigest()


class InstagramPost(models.Model):
    """One planned or published Instagram feed post per Indian event."""

    STATUS_DRAFT = "draft"
    STATUS_SCHEDULED = "scheduled"
    STATUS_PUBLISHED = "published"
    STATUS_FAILED = "failed"
    STATUS_CHOICES = [
        (STATUS_DRAFT, "Draft"),
        (STATUS_SCHEDULED, "Scheduled"),
        (STATUS_PUBLISHED, "Published"),
        (STATUS_FAILED, "Failed"),
    ]

    event = models.OneToOneField(Event, on_delete=models.CASCADE, related_name="instagram_post")
    caption = models.TextField()
    scheduled_at = models.DateTimeField(db_index=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_SCHEDULED, db_index=True)
    instagram_media_id = models.CharField(max_length=100, blank=True)
    last_error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["scheduled_at", "id"]

    def __str__(self):
        return f"{self.event.name} [{self.status}]"


# ---------------------------------------------------------------------------
# EventHost  (many-to-many with role)
# ---------------------------------------------------------------------------
class EventHost(models.Model):
    ROLE_CREATOR = "creator"
    ROLE_HOST = "host"
    ROLE_COHOST = "co-host"
    ROLE_CALENDAR_OWNER = "calendar_owner"
    ROLE_CHOICES = [
        (ROLE_CREATOR, "Creator"),
        (ROLE_HOST, "Host"),
        (ROLE_COHOST, "Co-Host"),
        (ROLE_CALENDAR_OWNER, "Calendar Owner"),
    ]

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="event_hosts")
    host = models.ForeignKey(Host, on_delete=models.CASCADE, related_name="event_hosts")
    role = models.CharField(max_length=30, choices=ROLE_CHOICES, default=ROLE_HOST)

    class Meta:
        unique_together = [("event", "host")]
        verbose_name = "Event–Host Link"
        verbose_name_plural = "Event–Host Links"

    def __str__(self):
        return f"{self.host} @ {self.event} [{self.role}]"


# ---------------------------------------------------------------------------
# EventSnapshot  (written only when content_hash changes)
# ---------------------------------------------------------------------------
class EventSnapshot(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="snapshots")
    content_hash = models.CharField(max_length=64)
    raw_json = models.JSONField(default=dict)
    captured_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Event Snapshot"
        verbose_name_plural = "Event Snapshots"
        ordering = ["-captured_at"]

    def __str__(self):
        return f"Snapshot {self.content_hash[:8]} for {self.event_id} at {self.captured_at}"


# ---------------------------------------------------------------------------
# CrawlTarget  (persistent frontier + dedup set)
# ---------------------------------------------------------------------------
class CrawlTarget(models.Model):
    KIND_SEED = "seed"
    KIND_CITY = "city"
    KIND_CATEGORY = "category"
    KIND_CALENDAR = "calendar"
    KIND_EVENT = "event"
    KIND_HOST_PROFILE = "host_profile"
    KIND_HOST_CALENDAR = "host_calendar"
    KIND_CHOICES = [
        (KIND_SEED, "Seed"),
        (KIND_CITY, "City"),
        (KIND_CATEGORY, "Category"),
        (KIND_CALENDAR, "Calendar"),
        (KIND_EVENT, "Event"),
        (KIND_HOST_PROFILE, "Host profile"),
        (KIND_HOST_CALENDAR, "Host calendar"),
    ]

    SOURCE_SEED = "seed"
    SOURCE_DISCOVERED = "discovered"
    SOURCE_MANUAL = "manual"
    SOURCE_CHOICES = [
        (SOURCE_SEED, "Seed"),
        (SOURCE_DISCOVERED, "Discovered"),
        (SOURCE_MANUAL, "Manual"),
    ]

    STATUS_PENDING = "pending"
    STATUS_IN_PROGRESS = "in_progress"
    STATUS_DONE = "done"
    STATUS_FAILED = "failed"
    STATUS_BLOCKED = "blocked"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_IN_PROGRESS, "In Progress"),
        (STATUS_DONE, "Done"),
        (STATUS_FAILED, "Failed"),
        (STATUS_BLOCKED, "Blocked"),
    ]

    url = models.CharField(max_length=2000, unique=True, db_index=True)
    kind = models.CharField(max_length=20, choices=KIND_CHOICES, default=KIND_SEED)
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES, default=SOURCE_DISCOVERED, db_index=True)
    luma_id = models.CharField(max_length=100, blank=True)
    country = models.CharField(max_length=100, blank=True, db_index=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING, db_index=True)
    priority = models.IntegerField(default=0, db_index=True)
    depth = models.IntegerField(default=0)
    discovered_from = models.ForeignKey(
        "self", null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name="discovered_targets",
    )

    attempts = models.IntegerField(default=0)
    last_status_code = models.IntegerField(null=True, blank=True)
    next_attempt_at = models.DateTimeField(null=True, blank=True, db_index=True)
    last_crawled_at = models.DateTimeField(null=True, blank=True)
    recrawl_after = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        verbose_name = "Crawl Target"
        verbose_name_plural = "Crawl Targets"
        ordering = ["-priority", "depth", "next_attempt_at"]
        indexes = [
            models.Index(fields=["status", "next_attempt_at"]),
            models.Index(fields=["status", "priority", "depth"]),
        ]

    def __str__(self):
        return f"[{self.status}] {self.kind}: {self.url}"


# ---------------------------------------------------------------------------
# Proxy
# ---------------------------------------------------------------------------
class Proxy(models.Model):
    PROTOCOL_HTTP = "http"
    PROTOCOL_HTTPS = "https"
    PROTOCOL_CHOICES = [
        (PROTOCOL_HTTP, "HTTP"),
        (PROTOCOL_HTTPS, "HTTPS"),
    ]

    ANONYMITY_ELITE = "elite"
    ANONYMITY_ANONYMOUS = "anonymous"
    ANONYMITY_TRANSPARENT = "transparent"
    ANONYMITY_CHOICES = [
        (ANONYMITY_ELITE, "Elite"),
        (ANONYMITY_ANONYMOUS, "Anonymous"),
        (ANONYMITY_TRANSPARENT, "Transparent"),
    ]

    host = models.CharField(max_length=255)
    port = models.IntegerField()
    protocol = models.CharField(max_length=10, choices=PROTOCOL_CHOICES, default=PROTOCOL_HTTP)
    country = models.CharField(max_length=5, blank=True)
    anonymity = models.CharField(max_length=20, blank=True)
    success_count = models.IntegerField(default=0)
    fail_count = models.IntegerField(default=0)
    consecutive_failures = models.IntegerField(default=0)
    score = models.FloatField(default=0.5, db_index=True)
    cooldown_until = models.DateTimeField(null=True, blank=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    active = models.BooleanField(default=True, db_index=True)

    class Meta:
        unique_together = [("host", "port", "protocol")]
        verbose_name = "Proxy"
        verbose_name_plural = "Proxies"
        ordering = ["-score"]

    def __str__(self):
        return f"{self.protocol}://{self.host}:{self.port} (score={self.score:.2f})"

    @property
    def url(self) -> str:
        return f"{self.protocol}://{self.host}:{self.port}"

    def is_available(self) -> bool:
        if not self.active:
            return False
        if self.cooldown_until and timezone.now() < self.cooldown_until:
            return False
        return True


# ---------------------------------------------------------------------------
# CrawlRun  (per-run counters)
# ---------------------------------------------------------------------------
CRAWL_RUN_ACTIVE_STATUSES = ("queued", "running", "paused")


class CrawlRun(models.Model):
    STATUS_QUEUED = "queued"
    STATUS_RUNNING = "running"
    STATUS_PAUSED = "paused"
    STATUS_COMPLETED = "completed"
    STATUS_FAILED = "failed"
    STATUS_STOPPED = "stopped"
    STATUS_CHOICES = [
        (STATUS_QUEUED, "Queued"),
        (STATUS_RUNNING, "Running"),
        (STATUS_PAUSED, "Paused"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_FAILED, "Failed"),
        (STATUS_STOPPED, "Stopped"),
    ]
    ACTIVE_STATUSES = CRAWL_RUN_ACTIVE_STATUSES

    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_COMPLETED, db_index=True)
    active_slot = models.PositiveSmallIntegerField(null=True, blank=True, editable=False)
    stats = models.JSONField(
        default=dict,
        help_text=(
            "Keys: pages_fetched, events_new, events_changed, "
            "hosts_discovered, blocks_hit, saturation_events, saturation_hosts"
        ),
    )

    class Meta:
        verbose_name = "Crawl Run"
        verbose_name_plural = "Crawl Runs"
        ordering = ["-started_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["active_slot"],
                condition=models.Q(active_slot=1),
                name="one_active_crawl_run",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(status__in=CRAWL_RUN_ACTIVE_STATUSES, active_slot=1)
                    | (~models.Q(status__in=CRAWL_RUN_ACTIVE_STATUSES) & models.Q(active_slot__isnull=True))
                ),
                name="crawl_run_active_slot_matches_status",
            ),
        ]

    def __str__(self):
        return f"CrawlRun started={self.started_at}"

    def increment(self, key: str, amount: int = 1):
        self.stats.setdefault(key, 0)
        self.stats[key] += amount

    def save_stats(self):
        self.save(update_fields=["stats"])


# ---------------------------------------------------------------------------
# SchemaObservation  (tracks field paths seen in __NEXT_DATA__)
# ---------------------------------------------------------------------------
class SchemaObservation(models.Model):
    path = models.CharField(
        max_length=500,
        help_text="Dot-separated path, e.g. props.pageProps.event.name",
    )
    page_kind = models.CharField(max_length=50)
    count = models.IntegerField(default=1)
    first_seen_at = models.DateTimeField(auto_now_add=True)
    last_seen_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("path", "page_kind")]
        verbose_name = "Schema Observation"
        verbose_name_plural = "Schema Observations"
        ordering = ["-count"]

    def __str__(self):
        return f"{self.page_kind}::{self.path} (n={self.count})"
