"""
crawler/items.py
----------------
Scrapy Item definitions for the Luma crawler.
"""
import scrapy


class EventItem(scrapy.Item):
    # Identity
    luma_id = scrapy.Field()
    slug = scrapy.Field()
    url = scrapy.Field()
    # Content
    name = scrapy.Field()
    description = scrapy.Field()
    # Times
    start_at = scrapy.Field()
    end_at = scrapy.Field()
    timezone = scrapy.Field()
    # Presentation
    cover_url = scrapy.Field()
    visibility = scrapy.Field()
    # Location
    location_type = scrapy.Field()
    venue_name = scrapy.Field()
    address = scrapy.Field()
    city = scrapy.Field()
    region = scrapy.Field()
    country = scrapy.Field()
    lat = scrapy.Field()
    lng = scrapy.Field()
    # Tickets
    is_free = scrapy.Field()
    price_min = scrapy.Field()
    price_max = scrapy.Field()
    currency = scrapy.Field()
    ticket_types = scrapy.Field()
    # Capacity
    capacity = scrapy.Field()
    is_sold_out = scrapy.Field()
    requires_approval = scrapy.Field()
    # Classification
    categories = scrapy.Field()
    tags = scrapy.Field()
    # Relations
    calendar_luma_id = scrapy.Field()
    calendar = scrapy.Field()
    calendar_slug = scrapy.Field()
    hosts = scrapy.Field()       # list of host ref dicts
    # Raw / meta
    raw_json = scrapy.Field()
    partial = scrapy.Field()
    is_backfilled = scrapy.Field()
    discovered_via = scrapy.Field()
    source_url = scrapy.Field()  # canonical URL this came from


class HostItem(scrapy.Item):
    luma_id = scrapy.Field()
    kind = scrapy.Field()        # 'user' or 'calendar'
    slug = scrapy.Field()
    name = scrapy.Field()
    bio = scrapy.Field()
    avatar_url = scrapy.Field()
    website = scrapy.Field()
    social_links = scrapy.Field()
    timezone = scrapy.Field()
    is_verified = scrapy.Field()
    joined_at = scrapy.Field()
    event_hosted_count = scrapy.Field()
    event_attended_count = scrapy.Field()
    event_together_count = scrapy.Field()
    raw_json = scrapy.Field()
    partial = scrapy.Field()
    events = scrapy.Field()      # list of event stub dicts
    personal_calendar_luma_id = scrapy.Field()
    source_url = scrapy.Field()


class FrontierItem(scrapy.Item):
    """Signals the pipeline to enqueue a new CrawlTarget."""
    url = scrapy.Field()
    kind = scrapy.Field()
    luma_id = scrapy.Field()
    country = scrapy.Field()
    priority = scrapy.Field()
    depth = scrapy.Field()
    cursor = scrapy.Field()
    cursor_resets = scrapy.Field()
    discovered_from_url = scrapy.Field()
    manual_submission_id = scrapy.Field()
    requeue = scrapy.Field()
