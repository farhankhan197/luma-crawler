"""
lumacrawl/models.py
-------------------
All eight Django models for the Luma event crawler.
Field list reflects real Luma __NEXT_DATA__ shapes discovered in Step Zero;
raw_json ensures no payload data is lost when typed columns miss something.
"""
import hashlib
import json
from django.conf import settings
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

    # A user host may own a personal calendar, revealed by an event or calendar
    # payload (``personal_user_api_id``). Both routes are then swept.
    personal_calendar = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="personal_owner_hosts",
    )

    # Privacy / exclusion
    excluded = models.BooleanField(
        default=False,
        help_text="Set True to clear profile data and prevent re-collection.",
    )
    opted_out = models.BooleanField(
        default=False, db_index=True,
        help_text="Owner asked not to be collected; profile fields are cleared.",
    )
    opted_out_at = models.DateTimeField(null=True, blank=True)
    opt_out_reason = models.TextField(blank=True)

    COVER_PERMISSION_NONE = "none"
    COVER_PERMISSION_GRANTED = "granted"
    COVER_PERMISSION_CHOICES = [
        (COVER_PERMISSION_NONE, "No permission"),
        (COVER_PERMISSION_GRANTED, "Permission granted"),
    ]
    cover_image_permission = models.CharField(
        max_length=20, choices=COVER_PERMISSION_CHOICES, default=COVER_PERMISSION_NONE,
        help_text="Only 'granted' allows a template to use the host's cover image.",
    )

    # Crawl metadata
    first_seen_at = models.DateTimeField(null=True, blank=True)
    last_crawled_at = models.DateTimeField(null=True, blank=True)

    # Sweep completeness. Timestamps are set only when a route's past list
    # reached its last page without error.
    SCOPE_IN = "IN"
    SCOPE_ALL = "ALL"
    SCOPE_CHOICES = [
        (SCOPE_IN, "India events"),
        (SCOPE_ALL, "All events"),
    ]

    ONLINE_RULE_STRICT = "strict"
    ONLINE_RULE_HOST_BASED = "host_based"
    ONLINE_RULE_CHOICES = [
        (ONLINE_RULE_STRICT, "Strict India timezone only (Asia/Kolkata or Asia/Calcutta)"),
        (ONLINE_RULE_HOST_BASED, "Host-based (India timezone or host is India-based)"),
    ]

    profile_swept_at = models.DateTimeField(null=True, blank=True)
    calendar_swept_at = models.DateTimeField(null=True, blank=True)
    past_events_complete = models.BooleanField(default=False, db_index=True)
    is_restricted = models.BooleanField(
        default=False,
        db_index=True,
        help_text="True if the host/calendar is member-only or returned HTTP 401/403 and should not be retried.",
    )
    past_events_scope = models.CharField(
        max_length=10,
        choices=SCOPE_CHOICES,
        null=True,
        blank=True,
        default=None,
        db_index=True,
        help_text="Scope under which past events were last fully swept ('IN' or 'ALL'). Null indicates unknown legacy sweep requiring re-sweep.",
    )
    past_events_online_rule = models.CharField(
        max_length=20,
        choices=ONLINE_RULE_CHOICES,
        null=True,
        blank=True,
        default=None,
        db_index=True,
        help_text="Online-event rule under which past events were last fully swept ('strict' or 'host_based').",
    )

    # Learning: EMA of new events found per host crawl
    yield_score = models.FloatField(
        default=0.5,
        help_text="Exponential moving average of new events per crawl.",
    )

    class Meta:
        verbose_name = "Host"
        verbose_name_plural = "Hosts"
        ordering = ["-yield_score", "-last_crawled_at"]
        indexes = [
            models.Index(fields=["kind", "past_events_complete"], name="idx_host_kind_complete"),
        ]

    def __str__(self):
        return f"{self.name or self.slug} ({self.luma_id})"

    def clear_profile(self, reason: str = ""):
        """Remove PII fields and mark excluded/opted out.

        Used by the ``exclude_host`` command and by the Data quality fix
        actions. The row is kept so re-collection can be blocked.
        """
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
        self.opted_out = True
        self.opted_out_at = self.opted_out_at or timezone.now()
        if reason:
            self.opt_out_reason = reason
        self.save(
            update_fields=[
                "name", "bio", "avatar_url", "website",
                "social_links", "timezone", "is_verified", "joined_at",
                "event_hosted_count", "event_attended_count", "event_together_count",
                "raw_json", "excluded", "opted_out", "opted_out_at", "opt_out_reason",
            ]
        )

    def is_india_based(self) -> bool:
        """Return True if host or calendar is established in the database as India-based.

        Criteria:
        1. Timezone matches exact 'Asia/Kolkata' or 'Asia/Calcutta' (never substring 'ist').
        2. Has at least one associated physical event located in India (country='IN')
           via calendar_events or event_hosts.
        """
        if self.timezone:
            tz = self.timezone.strip().lower()
            if tz in ("asia/kolkata", "asia/calcutta"):
                return True
        if self.calendar_events.filter(country="IN").exists():
            return True
        if self.event_hosts.filter(event__country="IN").exists():
            return True
        return False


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

    VIA_CALENDAR = "calendar"
    VIA_PROFILE = "profile"
    VIA_DISCOVER = "discover"
    VIA_MANUAL = "manual"
    VIA_CHOICES = [
        (VIA_CALENDAR, "Host calendar"),
        (VIA_PROFILE, "Host profile"),
        (VIA_DISCOVER, "Discover"),
        (VIA_MANUAL, "Manual"),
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
    venue_name = models.TextField(blank=True)
    address = models.TextField(blank=True)
    city = models.CharField(max_length=255, blank=True, db_index=True)
    region = models.CharField(max_length=255, blank=True)
    country = models.CharField(max_length=100, blank=True)
    lat = models.FloatField(null=True, blank=True)
    lng = models.FloatField(null=True, blank=True)
    geocoded_address = models.TextField(blank=True)
    geocoded_venue_name = models.TextField(blank=True)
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

    # Editorial flags
    never_promote = models.BooleanField(
        default=False, db_index=True,
        help_text="Exclude from routing even if an event would otherwise qualify.",
    )
    spotlight = models.BooleanField(default=False)
    review_dismissed = models.BooleanField(
        default=False, db_index=True,
        help_text="Hidden from the Needs review page by an editor.",
    )

    # Provenance and detail completeness
    discovered_via = models.CharField(
        max_length=20, choices=VIA_CHOICES, blank=True, db_index=True,
        help_text="Route that first found this event: calendar, profile, discover or manual.",
    )
    is_partial = models.BooleanField(
        default=False, db_index=True,
        help_text="True while only a list record has been seen; clears after the detail fetch.",
    )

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
    is_backfilled = models.BooleanField(default=False, db_index=True)
    is_out_of_scope = models.BooleanField(
        default=False, db_index=True,
        help_text="Flagged True when an event does not satisfy the active scope or online-event rule.",
    )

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
            models.Index(fields=["is_backfilled", "start_at"], name="idx_event_backfill_start"),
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
    KIND_CALENDAR_HISTORY = "calendar_history"
    KIND_PROFILE_HISTORY = "profile_history"
    KIND_CHOICES = [
        (KIND_SEED, "Seed"),
        (KIND_CITY, "City"),
        (KIND_CATEGORY, "Category"),
        (KIND_CALENDAR, "Calendar"),
        (KIND_EVENT, "Event"),
        (KIND_HOST_PROFILE, "Host profile"),
        (KIND_HOST_CALENDAR, "Host calendar"),
        (KIND_CALENDAR_HISTORY, "Calendar history"),
        (KIND_PROFILE_HISTORY, "Profile history"),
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
    STATUS_DEFERRED = "deferred"
    STATUS_RESTRICTED = "restricted"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_IN_PROGRESS, "In Progress"),
        (STATUS_DONE, "Done"),
        (STATUS_FAILED, "Failed"),
        (STATUS_BLOCKED, "Blocked"),
        (STATUS_DEFERRED, "Deferred"),
        (STATUS_RESTRICTED, "Restricted"),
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
    manual_submission_id = models.PositiveBigIntegerField(null=True, blank=True, db_index=True)

    cursor = models.CharField(max_length=500, blank=True)
    cursor_resets = models.IntegerField(default=0)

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
            models.Index(fields=["status", "kind", "priority", "next_attempt_at"], name="idx_target_sched_prio"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["kind", "luma_id"],
                condition=~models.Q(luma_id=""),
                name="uniq_target_kind_luma_id",
            ),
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
    profile = models.ForeignKey("RunProfile", null=True, blank=True, on_delete=models.SET_NULL, related_name="runs")
    started_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="crawl_runs")
    heartbeat_at = models.DateTimeField(null=True, blank=True, db_index=True)
    process_id = models.PositiveIntegerField(null=True, blank=True)
    process_identity = models.CharField(max_length=64, blank=True)
    process_started_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_COMPLETED, db_index=True)
    scope = models.CharField(
        max_length=10,
        choices=Host.SCOPE_CHOICES,
        default=Host.SCOPE_IN,
        db_index=True,
        help_text="Active crawler scope for this run: IN or ALL.",
    )
    online_event_rule = models.CharField(
        max_length=20,
        choices=Host.ONLINE_RULE_CHOICES,
        default=Host.ONLINE_RULE_STRICT,
        db_index=True,
        help_text="Active online event rule for this run: strict or host_based.",
    )
    active_slot = models.PositiveSmallIntegerField(null=True, blank=True, editable=False)
    stats = models.JSONField(
        default=dict,
        help_text=(
            "Keys: pages_fetched, events_new, events_changed, "
            "hosts_discovered, blocks_hit, saturation_events, saturation_hosts"
        ),
    )
    events = models.JSONField(default=list, blank=True)
    report_sent_at = models.DateTimeField(null=True, blank=True)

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

    @property
    def report_text(self):
        stats = self.stats or {}
        return (
            f"Run #{self.pk} ({self.profile.name if self.profile_id else 'Legacy run'}) "
            f"finished as {self.get_status_display()}. Pages: {stats.get('pages_fetched', 0)}; "
            f"new events: {stats.get('events_new', 0)}; updated events: {stats.get('events_changed', 0)}; "
            f"cancelled events: {stats.get('events_cancelled', 0)}; "
            f"hosts discovered: {stats.get('hosts_discovered', 0)}; "
            f"truncated: {stats.get('items_truncated', 0)}; dropped: {stats.get('items_dropped', 0)}."
        )


class RunProfile(models.Model):
    slug = models.SlugField(max_length=40, unique=True)
    name = models.CharField(max_length=100)
    options = models.JSONField(default=dict)
    enabled = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class CrawlControl(models.Model):
    STATE_RUNNING = "running"
    STATE_PAUSED = "paused"
    STATE_STOPPED = "stopped"
    STATE_CHOICES = [
        (STATE_RUNNING, "Running"),
        (STATE_PAUSED, "Paused"),
        (STATE_STOPPED, "Stopped"),
    ]

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    state = models.CharField(max_length=20, choices=STATE_CHOICES, default=STATE_STOPPED)
    pause_reason = models.CharField(max_length=500, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
    scheduler_heartbeat_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(id=1), name="crawl_control_singleton_id")]

    @classmethod
    def get_solo(cls):
        control, _ = cls.objects.get_or_create(pk=1)
        return control


class CrawlScope(models.Model):
    """Versioned allow-list for the geographical and category crawl boundary."""

    version = models.PositiveIntegerField(unique=True)
    countries = models.JSONField(default=list, blank=True)
    cities = models.JSONField(default=list, blank=True)
    categories = models.JSONField(default=list, blank=True)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="crawl_scope_versions",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-version"]

    @classmethod
    def current(cls):
        return cls.objects.order_by("-version").first()


class CrawlSchedule(models.Model):
    name = models.CharField(max_length=100)
    profile = models.ForeignKey(RunProfile, on_delete=models.PROTECT, related_name="schedules")
    enabled = models.BooleanField(default=True)
    timezone = models.CharField(max_length=64, default="Asia/Kolkata")
    weekdays = models.JSONField(default=list, help_text="ISO weekdays, Monday=1 through Sunday=7.")
    local_time = models.TimeField()
    next_run_at = models.DateTimeField(null=True, blank=True, db_index=True)
    last_run_at = models.DateTimeField(null=True, blank=True)
    last_result = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="crawl_schedules",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["next_run_at", "name"]

    def __str__(self):
        return self.name


class RequestRateState(models.Model):
    key = models.CharField(max_length=40, primary_key=True, default="global")
    next_allowed_at = models.DateTimeField(default=timezone.now)


class UrlSubmission(models.Model):
    TYPE_EVENT = "event"
    TYPE_CALENDAR = "calendar"
    TYPE_USER_PROFILE = "user_profile"
    TYPE_CITY = "city"
    TYPE_CATEGORY = "category"
    TYPE_CHOICES = [
        (TYPE_EVENT, "Event"), (TYPE_CALENDAR, "Calendar"),
        (TYPE_USER_PROFILE, "User profile"), (TYPE_CITY, "City"),
        (TYPE_CATEGORY, "Category"),
    ]
    STATUS_QUEUED = "queued"
    STATUS_TYPE_MISMATCH = "type_mismatch"
    STATUS_INVALID = "invalid"
    STATUS_DUPLICATE = "duplicate"
    STATUS_CHOICES = [
        (STATUS_QUEUED, "Queued"), (STATUS_TYPE_MISMATCH, "Type mismatch"),
        (STATUS_INVALID, "Invalid"), (STATUS_DUPLICATE, "Duplicate"),
    ]

    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL,
        related_name="url_submissions",
    )
    declared_type = models.CharField(max_length=20, choices=TYPE_CHOICES)
    url = models.CharField(max_length=2000)
    canonical_url = models.CharField(max_length=2000, db_index=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_QUEUED)
    error_message = models.CharField(max_length=500, blank=True)
    target = models.ForeignKey(
        CrawlTarget, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="submissions",
    )
    recrawl = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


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


# ---------------------------------------------------------------------------
# Spec 005 — categories, routing, templates and drafts
# ---------------------------------------------------------------------------
class Category(models.Model):
    """A global Luma category. Pages choose which categories they carry."""

    slug = models.CharField(
        max_length=100, unique=True,
        help_text="Luma's own category slug, e.g. tech or cooking.",
    )
    name = models.CharField(max_length=255)
    keywords = models.JSONField(default=list, blank=True)
    hashtags = models.JSONField(default=list, blank=True)
    weight = models.FloatField(default=1.0, help_text="Multiplier applied to this category's score.")
    is_launch = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "Categories"
        ordering = ["name"]
        indexes = [models.Index(fields=["is_launch"])]

    def __str__(self):
        return f"{self.name} ({self.slug})"


class PageCategory(models.Model):
    page = models.ForeignKey("accounts.InstagramPage", on_delete=models.CASCADE, related_name="page_categories")
    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name="page_categories")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["page", "category"], name="uniq_page_category")]
        ordering = ["page__name", "category__name"]

    def __str__(self):
        return f"{self.page} — {self.category}"


class RoutingConfig(models.Model):
    """Editable scoring weights, thresholds and routing limits (singleton)."""

    RECURRING_FIRST = "first"
    RECURRING_ALL = "all"
    RECURRING_CHOICES = [(RECURRING_FIRST, "First occurrence only"), (RECURRING_ALL, "Every occurrence")]

    weight_luma_category = models.PositiveIntegerField(default=40)
    weight_title_keyword = models.PositiveIntegerField(default=30)
    weight_description_keyword = models.PositiveIntegerField(default=15)
    weight_tag = models.PositiveIntegerField(default=10)
    weight_host_history = models.PositiveIntegerField(default=20)
    threshold_routed = models.PositiveIntegerField(default=60)
    threshold_review = models.PositiveIntegerField(default=30)
    max_pages_per_event = models.PositiveIntegerField(default=2)
    recurring_policy = models.CharField(max_length=10, choices=RECURRING_CHOICES, default=RECURRING_FIRST)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Routing configuration"
        verbose_name_plural = "Routing configuration"

    @classmethod
    def load(cls):
        config, _ = cls.objects.get_or_create(pk=1)
        return config

    def __str__(self):
        return "Routing configuration"


class BlocklistKeyword(models.Model):
    keyword = models.CharField(max_length=255, unique=True)
    reason = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["keyword"]

    def __str__(self):
        return self.keyword


class RoutingRule(models.Model):
    page = models.ForeignKey("accounts.InstagramPage", on_delete=models.CASCADE, related_name="routing_rules")
    name = models.CharField(max_length=255)
    conditions = models.JSONField(default=dict, blank=True)
    enabled = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["page__name", "name"]

    def __str__(self):
        return f"{self.page}: {self.name}"


class RoutingDecision(models.Model):
    OUTCOME_ROUTED = "routed"
    OUTCOME_REVIEW = "review"
    OUTCOME_SKIPPED = "skipped"
    OUTCOME_CHOICES = [
        (OUTCOME_ROUTED, "Routed"),
        (OUTCOME_REVIEW, "Needs review"),
        (OUTCOME_SKIPPED, "Skipped"),
    ]

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="routing_decisions")
    page = models.ForeignKey(
        "accounts.InstagramPage", null=True, blank=True,
        on_delete=models.CASCADE, related_name="routing_decisions",
    )
    outcome = models.CharField(max_length=20, choices=OUTCOME_CHOICES, db_index=True)
    score = models.IntegerField(default=0)
    reason = models.TextField(blank=True)
    run_id = models.CharField(max_length=40, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [models.Index(fields=["event", "outcome"]), models.Index(fields=["page", "outcome"])]

    def __str__(self):
        return f"{self.event_id} → {self.page_id or '-'}: {self.outcome} ({self.score})"


class Template(models.Model):
    KIND_IMAGE = "image"
    KIND_CAPTION = "caption"
    KIND_CHOICES = [(KIND_IMAGE, "Image"), (KIND_CAPTION, "Caption")]

    page = models.ForeignKey("accounts.InstagramPage", on_delete=models.CASCADE, related_name="templates")
    kind = models.CharField(max_length=10, choices=KIND_CHOICES)
    definition = models.JSONField(default=dict, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["page__name", "kind", "-version"]
        indexes = [models.Index(fields=["page", "kind", "is_active"])]

    def __str__(self):
        return f"{self.page} {self.kind} template v{self.version}"


class SettingsVersion(models.Model):
    model = models.CharField(max_length=100, db_index=True)
    object_id = models.CharField(max_length=100, db_index=True)
    snapshot = models.JSONField(default=dict)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="settings_versions",
    )
    changed_at = models.DateTimeField(auto_now_add=True, db_index=True)
    note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-changed_at", "-pk"]

    def __str__(self):
        return f"{self.model}#{self.object_id} at {self.changed_at}"


class Post(models.Model):
    """A draft or later-stage post for one page and event (Spec 005 creates drafts)."""

    STATE_DRAFT = "draft"
    STATE_IN_REVIEW = "in_review"
    STATE_APPROVED = "approved"
    STATE_SCHEDULED = "scheduled"
    STATE_HELD = "held"
    STATE_PRACTICE_PUBLISHED = "practice_published"
    STATE_REJECTED = "rejected"
    STATE_EXPIRED = "expired"
    STATE_FAILED = "failed"
    STATE_CHOICES = [
        (STATE_DRAFT, "Draft"),
        (STATE_IN_REVIEW, "In review"),
        (STATE_APPROVED, "Approved"),
        (STATE_SCHEDULED, "Scheduled"),
        (STATE_HELD, "Held"),
        (STATE_PRACTICE_PUBLISHED, "Practice published"),
        (STATE_REJECTED, "Rejected"),
        (STATE_EXPIRED, "Expired"),
        (STATE_FAILED, "Failed"),
    ]

    page = models.ForeignKey("accounts.InstagramPage", on_delete=models.CASCADE, related_name="posts")
    event = models.ForeignKey(Event, null=True, blank=True, on_delete=models.CASCADE, related_name="posts")
    state = models.CharField(max_length=30, choices=STATE_CHOICES, default=STATE_DRAFT, db_index=True)
    image_url = models.CharField(max_length=500, blank=True)
    caption = models.TextField(blank=True)
    alt_text = models.TextField(blank=True)
    scheduled_for = models.DateTimeField(null=True, blank=True, db_index=True)
    event_snapshot = models.JSONField(default=dict, blank=True)
    event_hash = models.CharField(max_length=64, blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="approved_posts",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    reject_reason = models.TextField(blank=True)
    held_reason = models.TextField(blank=True)
    error = models.TextField(blank=True)
    container_id = models.CharField(max_length=255, blank=True)
    ig_media_id = models.CharField(max_length=255, blank=True)
    permalink = models.URLField(max_length=2000, blank=True)
    is_roundup = models.BooleanField(default=False)
    legacy = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["page", "event"], condition=models.Q(is_roundup=False),
                name="uniq_page_event_single_post",
            ),
        ]
        indexes = [models.Index(fields=["page", "state"])]

    def __str__(self):
        return f"{self.page} — {self.event or 'roundup'} [{self.state}]"


# ---------------------------------------------------------------------------
# Spec 006 — Post approvals, comments, logs, notifications, emergency stop
# ---------------------------------------------------------------------------
class PostApproval(models.Model):
    """Stores individual approval votes (supports two-approvals)."""
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="approvals")
    approver = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    approved_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["post", "approver"], name="uniq_post_approval_per_approver"),
        ]
        ordering = ["approved_at"]

    def __str__(self):
        return f"{self.post_id} approved by {self.approver_id}"


class PostComment(models.Model):
    """Reviewer comments on a post."""
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"Comment by {self.author_id} on {self.post_id}"


class PracticePublishLog(models.Model):
    """Append-only record of what a practice publish would have sent."""
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="practice_logs")
    payload = models.JSONField(default=dict)
    published_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-published_at"]

    def __str__(self):
        return f"Practice log for {self.post_id} at {self.published_at}"


class Notification(models.Model):
    """In-app notification for a user."""
    KIND_HELD = "held"
    KIND_FAILED = "failed"
    KIND_DIGEST = "digest"
    KIND_EMERGENCY_STOP = "emergency_stop"
    KIND_APPROVER_DROP = "approver_drop"
    KIND_CHOICES = [
        (KIND_HELD, "Held"),
        (KIND_FAILED, "Failed"),
        (KIND_DIGEST, "Daily digest"),
        (KIND_EMERGENCY_STOP, "Emergency stop"),
        (KIND_APPROVER_DROP, "Approver count drop"),
    ]

    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    kind = models.CharField(max_length=30, choices=KIND_CHOICES)
    page = models.ForeignKey("accounts.InstagramPage", null=True, blank=True, on_delete=models.SET_NULL)
    post = models.ForeignKey(Post, null=True, blank=True, on_delete=models.SET_NULL)
    body = models.TextField(blank=True)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Notification({self.kind}) to {self.recipient_id}"


class EmergencyStop(models.Model):
    """Global or per-page emergency stop record."""
    SCOPE_GLOBAL = "global"
    SCOPE_PAGE = "page"
    SCOPE_CHOICES = [(SCOPE_GLOBAL, "Global"), (SCOPE_PAGE, "Page")]

    scope = models.CharField(max_length=10, choices=SCOPE_CHOICES)
    page = models.ForeignKey("accounts.InstagramPage", null=True, blank=True, on_delete=models.CASCADE)
    activated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="emergency_stops_activated"
    )
    activated_at = models.DateTimeField(auto_now_add=True)
    cleared_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="emergency_stops_cleared"
    )
    cleared_at = models.DateTimeField(null=True, blank=True)
    reason = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["scope"],
                condition=models.Q(cleared_at__isnull=True, scope="global"),
                name="uniq_active_global_stop",
            ),
            models.UniqueConstraint(
                fields=["scope", "page"],
                condition=models.Q(cleared_at__isnull=True, scope="page"),
                name="uniq_active_page_stop",
            ),
        ]
        ordering = ["-activated_at"]

    def __str__(self):
        return f"EmergencyStop({self.scope}, page={self.page_id}, active={self.cleared_at is None})"

