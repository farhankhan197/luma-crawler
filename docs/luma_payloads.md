# Luma payloads (live capture, 2026-11-17)

This document records the real Luma response shapes used by Spec 004. Captures
were taken with the polite crawler User-Agent
`LumaResearchCrawler/1.0 (+mailto:research@example.com)`, a 2.5 s pause between
page fetches, no proxies, and `ROBOTSTXT_OBEY` behaviour. At most 20 dynamic
pages and paging API calls were used. Raw HTML was not committed; sanitized
fixtures live in `tests/fixtures/live/`.

## robots.txt

`https://luma.com/robots.txt` returned HTTP 200 with this body:

```text
User-agent: Googlebot
Disallow: /social-share
Disallow: /in/
Disallow: /company/
Disallow: /session-*

Sitemap: https://sitemap.luma.com/sitemap.xml
```

There is no `User-agent: *` group. The only rules name Googlebot, so they do not
apply to `LumaResearchCrawler`. None of the paths needed by this spec
(`/discover/...`, `/<event-slug>`, `/<calendar-slug>`, `/user/...`) are
disallowed. A public sitemap URL is advertised, contrary to the earlier research
note; Spec 004 does not use it. The owner still needs to confirm that bulk
collection is acceptable under Luma's Terms.

## Captured page types

| Type | URL used | Browser shape | Fixture |
| --- | --- | --- | --- |
| Event | `https://luma.com/3taes3a9` | `initialData.kind = "event"` | `tests/fixtures/live/event.json` |
| Calendar | `https://luma.com/photo-walks` | `initialData.kind = "calendar"` | `tests/fixtures/live/calendar.json` |
| User profile | `https://luma.com/user/theayovira` | no `kind`; `initialData.user` | `tests/fixtures/live/profile.json` |
| City | `https://luma.com/new-delhi` | `initialData.kind = "discover-place"` | `tests/fixtures/live/city.json` |
| Category | `https://luma.com/discover/new-delhi/fitness` | `pageProps.categoryPage` + `initialEvents` | `tests/fixtures/live/category.json` |

A personal calendar URL of the form `/calendar/<cal-api-id>` returned HTTP 200
but redirected to the owner's `/user/<username>` page. Personal calendars must
therefore be swept through the calendar JSON API (below), not by fetching the
`/calendar/<id>` HTML.

## Classification paths

The classifier must use JSON shape, not the URL:

| Type | Decisive paths |
| --- | --- |
| Event | `props.pageProps.initialData.kind == "event"` and `.data.event` |
| Calendar | `props.pageProps.initialData.kind == "calendar"` and `.data.calendar` |
| Profile | `props.pageProps.initialData.user` exists and `kind` is absent |
| City | `initialData.kind == "discover-place"`; or `pageProps.place` with `pageProps.initialEvents` |
| Category | `pageProps.categoryPage` with `pageProps.initialEvents` |
| Discover landing | `initialData.places` and/or `initialData.categories` |

## Event page

Fixture root: `props.pageProps.initialData`.

| Event model field | Real path | Notes |
| --- | --- | --- |
| `luma_id` | `data.event.api_id` | Also `data.api_id`; value starts `evt-`. |
| `slug` | `data.event.url` | Despite the name this is the bare slug, not a URL. |
| `url` | absent | Build `https://luma.com/<data.event.url>`. |
| `name` | `data.event.name` | |
| `description` | `data.description_mirror` or `data.event.description` | `description_mirror` is a ProseMirror document. |
| `description_status` | derived | `present` when text is non-empty, `blank` otherwise. |
| `start_at` | `data.event.start_at` | ISO 8601 UTC. |
| `end_at` | `data.event.end_at` | ISO 8601 UTC. |
| `timezone` | `data.event.timezone` | IANA name. |
| `cover_url` | `data.event.cover_url` | Also `data.cover_image`. |
| `visibility` | `data.event.visibility` | |
| `location_type` | `data.event.location_type` | `offline`, `online`, `hybrid`. |
| `venue_name` | `data.event.geo_address_info.description` | Empty for many events; fall back to the venue portion of `full_address`. |
| `address` | `data.event.geo_address_info.full_address` | |
| `city` | `data.event.geo_address_info.city` | |
| `region` | `data.event.geo_address_info.region` | |
| `country` | `data.event.geo_address_info.country_code` | ISO code, for example `IN`. |
| `lat` | `data.event.coordinate.latitude` | Also `geo_address_info.place_coordinate.latitude`. |
| `lng` | `data.event.coordinate.longitude` | Also `geo_address_info.place_coordinate.longitude`. |
| `is_free` | `data.ticket_info.is_free` | |
| `price_min` | `data.ticket_info.price` | `null` for free events. |
| `price_max` | `data.ticket_info.max_price` | |
| `currency` | `data.ticket_types[].currency` | `null` in the captured sample. |
| `ticket_types` | `data.ticket_types` | Rich objects with capacity and approval fields. |
| `capacity` | `data.ticket_types[].max_capacity` | Absent (`null`) when unlimited. |
| `is_sold_out` | `data.ticket_info.is_sold_out` or `data.sold_out` | |
| `requires_approval` | `data.ticket_info.require_approval` | |
| `categories` | `data.categories` | List of category objects with `api_id`, `slug`, `name`. |
| `tags` | absent | Event pages did not expose tags; list entries expose `tags`. |
| `calendar` | `data.calendar` | `api_id`, `slug`, `name`, `personal_user_api_id`, `is_personal`. |
| `hosts` | `data.hosts[]` | Public user objects; `api_id`, `username`, `name`, social fields. |
| `raw_json` | `data` | Store the whole page payload. |
| `content_hash` | computed | Hash of the normalised `raw_json`. |
| `is_removed` | derived | Set when an event target returns 404. |

## Calendar page and paging

Fixture root: `props.pageProps.initialData` with `kind = "calendar"`.

- Calendar profile fields are under `data.calendar`, not directly under `data`.
- `data.upcoming.entries` holds the server-rendered upcoming list and
  `data.upcoming.has_more` is a boolean.
- No past list is server-rendered. The UI selects past with the page query
  parameter `?period=past`, but the entries are fetched client-side.

Past and future are both paged through the JSON API:

```text
GET https://api.luma.com/calendar/get-items
    ?calendar_api_id=cal-...
    &period=future|past
    &pagination_limit=20
    &pagination_cursor=<next_cursor from the previous response>
```

Response shape:

```json
{"entries": [...], "has_more": true, "next_cursor": "eyJzdiI6..."}
```

The first request omits `pagination_cursor`. Stop when `has_more` is false. A
request for the personal calendar `cal-5Z7kwaIKuLJYMYZ` returned 4 past events
in two pages with `pagination_limit=2`, confirming that `pagination_cursor` is
the correct parameter and `next_cursor` is the cursor value.

## User profile page and paging

Fixture root: `props.pageProps.initialData`.

- `user` holds `api_id`, `username`, `name`, `bio_short`, `avatar_url`,
  `website`, social handles, `is_verified`, `timezone`.
- Counts are at `event_hosted_count`, `event_attended_count`,
  `event_together_count`; `joined_at` is a sibling.
- Hosted events are not server-rendered.

The profile route uses the same cursor contract:

```text
GET https://api.luma.com/user/profile/events-hosting
    ?user_api_id=usr-...
    &period=future|past
    &pagination_limit=20
    &pagination_cursor=<next_cursor>
```

Related endpoints seen in the page bundle, not used by this spec:
`/user/profile/events-together` and `/user/profile/events`.

## List entry shape (calendar and profile API)

Every `entries[]` item is a partial event record:

| Path | Meaning |
| --- | --- |
| `api_id` | Calendar-entry id, not the event id. |
| `event` | Partial event object (23 keys). |
| `event.api_id` | Event `luma_id`. |
| `event.url` | Bare event slug. |
| `event.name`, `event.start_at`, `event.end_at`, `event.timezone` | Core event facts. |
| `event.geo_address_info` | City, region, country code, full address, coordinates. |
| `event.coordinate` | Latitude and longitude. |
| `event.cover_url`, `event.social_image_url` | Images. |
| `event.calendar_api_id` | Owning calendar. |
| `event.visibility`, `event.location_type` | Visibility and location kind. |
| `calendar` | Full calendar object; `personal_user_api_id` identifies a personal calendar. |
| `hosts[]` | Full public user objects, including co-hosts. |
| `ticket_info` | `is_free`, `price`, `max_price`, `is_sold_out`, `require_approval`. |
| `tags` | Present on calendar entries; empty in the capture. |

List records have no description, categories, ticket types, or capacity. They
must be flagged partial and their event page queued so the detail fetch fills
the gaps.

## City page

Fixture root: `props.pageProps.initialData` with `kind = "discover-place"`.

- `data.place` holds `api_id` (starts `discplace-`), `slug`, `name`,
  `description`, `event_count`, coordinates, timezone.
- `data.events` holds partial event entries in the same shape as the list API.
- Older responses use `pageProps.place` plus `pageProps.initialEvents`.

## Category page

Fixture root: `props.pageProps`.

- `place` is the city (`discplace-...`).
- `categoryPage.category` holds `api_id` (`disccat-...`), `slug`, `name`,
  `page_title`, `event_count`.
- `initialEvents` holds 15 partial event entries.

The paginated discover API is called from the page bundle as:

```text
GET https://api.luma.com/discover/get-paginated-events
    ?discover_place_api_id=discplace-...
    &discover_category_api_id=disccat-...   (optional)
    &pagination_limit=20
    &pagination_cursor=<next_cursor>
```

The `discover_place_api_id` and `discover_category_api_id` argument names are
confirmed in the page bundle. The cursor parameter follows the same
`pagination_cursor` / `next_cursor` contract used by the two host routes; it was
not exercised live because the category page already supplied 15 events and the
spec's paging requirement applies to the host routes.

## Fields that could not be found

- Event `tags` on an event detail page (only list entries carry `tags`).
- A stable venue name on every event; `geo_address_info.description` is often
  empty.
- Ticket capacity on the captured free event (`max_capacity` is `null`).
- Any past-event list in server-rendered calendar or profile HTML. Both require
  the JSON API.
- Category pagination was not exercised live; the parameter names come from the
  page bundle, not a captured response.
