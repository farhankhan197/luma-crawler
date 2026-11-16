# Luma Payload Field Paths

**Author:** Verified from live Luma SSR payloads  
**Last updated:** November 2026  
**Status:** Verified against live responses and stored fixtures (`tests/fixtures/*.json`)

---

## How Luma Embeds Data

Every public Luma page is a Next.js server-rendered application. The entire page state is embedded directly within an inline script tag:

```html
<script id="__NEXT_DATA__" type="application/json">{ ... }</script>
```

The outer JSON envelope has the following structure across all routes:

```json
{
  "props": {
    "pageProps": {
      "initialData": { ... }
    }
  },
  "page": "/[slug]",
  "query": { "slug": "..." },
  "buildId": "...",
  "runtimeConfig": {}
}
```

> [!IMPORTANT]
> All page payloads live under `props.pageProps.initialData`. Luma differentiates page types using `initialData.kind` or the presence of top-level keys within `initialData`.

---

## Page Classification Logic

Page classification is implemented in `crawler/urls.py` via `classify_page(next_data)`:

| Page Kind | Condition |
| :--- | :--- |
| **event** | `initialData.kind == "event"` |
| **city** | `initialData.kind == "discover-place"` |
| **calendar** | `initialData.kind == "calendar"` |
| **category** | `initialData.kind == "category"` |
| **discover** | `initialData` contains `"places"` or `"categories"` (no `kind` field) |
| **host** | `initialData` contains `"user"` (no `kind` field) |
| **unknown** | Fallback if None of the above match |

---

## 1. Discover Page (`luma.com/discover`)

**Classification key:** `initialData` has `"places"` and/or `"categories"`

```
props.pageProps.initialData
  .places[]
    .place
      .api_id                       → "discplace-..."
      .slug                         → e.g. "new-delhi", "sf", "nyc"
      .name                         → e.g. "New Delhi"
      .coordinate                   → {"latitude": float, "longitude": float}
      .timezone                     → e.g. "Asia/Calcutta"
      .event_count                  → int
    .events[]                       → Upcoming events in this place
      .api_id                       → "evt-..."
      .event
        .name                       → event title
        .start_at                   → ISO 8601 string
        .end_at                     → ISO 8601 string
      .hosts[]
        .api_id                     → "usr-..."
        .name                       → host display name
  .categories[]
    .api_id                         → "cat-tech", "cat-family", etc.
    .category
      .api_id                       → category ID
      .slug                         → e.g. "family", "tech"
      .name                         → e.g. "Family", "Tech"
      .event_count                  → int
  .calendars[]
    .calendar
      .api_id                       → "cal-..."
      .slug                         → calendar handle
      .name                         → calendar title
```

---

## 2. Event Page (`luma.com/<event-slug>`)

**Classification key:** `initialData.kind == "event"`  
**Data container:** `initialData.data`

```
props.pageProps.initialData
  .kind                             → "event"
  .data
    .api_id                         → "evt-..." (Unique Luma Event ID)
    .start_at                       → ISO 8601 string / timestamp (top-level or in .event)
    .end_at                         → ISO 8601 string / timestamp
    .calendar                       → Calendar / Community object
      .api_id                       → "cal-..."
      .slug                         → calendar slug
      .name                         → calendar name
    .event                          → Core event metadata dictionary
      .name                         → Event title
      .description                  → Plain text / markdown / HTML description
      .start_at                     → UTC start datetime
      .end_at                       → UTC end datetime
      .timezone                     → e.g. "America/New_York", "Asia/Kolkata"
      .cover_url                    → Header / cover image URL
      .visibility                   → "public" | "unlisted"
      .location_type                → "offline" | "online" | "hybrid"
      .geo_address_json / .geo
        .full_address               → venue street address
        .city                       → city name
        .city_state                 → city/state string
        .country_code               → 2-letter ISO code
        .latitude / .lat            → float
        .longitude / .lng           → float
      .ticket_types[]
        .name                       → ticket tier name
        .price / .amount            → numeric / float
        .currency                   → "USD", "INR", etc.
      .is_free                      → boolean
      .capacity                     → int or null
      .sold_out                     → boolean
      .requires_approval            → boolean
      .categories[]                 → list of category strings
      .tags[]                       → list of tag strings
    .hosts[]                        → List of host profiles
      .api_id                       → "usr-..."
      .username                     → profile slug (for luma.com/user/<username>)
      .first_name                   → string
      .last_name                    → string
      .name                         → full name (if provided)
      .avatar_url                   → profile image URL
      .role                         → "creator" | "host" | "co-host"
      .instagram_handle             → string or null
      .linkedin_handle              → string or null
      .twitter_handle               → string or null
      .website                      → URL string or null
```

---

## 3. Host / User Profile (`luma.com/user/<username>`)

**Classification key:** `initialData` contains `"user"` (no `kind` field)

```
props.pageProps.initialData
  .user
    .api_id                         → "usr-..."
    .username                       → URL slug
    .first_name                     → string
    .last_name                      → string
    .name                           → formatted full name
    .bio_short / .bio               → short biography
    .avatar_url                     → image URL
    .website                        → external website URL
    .instagram_handle               → handle without '@'
    .linkedin_handle                → handle or vanity path
    .twitter_handle                 → handle without '@'
  .hosted_events[]                  → List of events hosted by this user
    .api_id                         → "evt-..."
    .event
      .name                         → event title
      .slug                         → URL slug
  .event_hosted_count               → integer count
  .event_attended_count             → integer count
```

---

## 4. City / Place Page (`luma.com/<place-slug>`, e.g. `luma.com/sf`)

**Classification key:** `initialData.kind == "discover-place"`  
**Data container:** `initialData.data`

```
props.pageProps.initialData
  .kind                             → "discover-place"
  .data
    .api_id                         → "discplace-..."
    .slug                           → "sf", "new-delhi", etc.
    .name                           → "San Francisco"
    .events[]                       → Upcoming events in place
      .api_id                       → "evt-..."
      .event
        .name                       → event name
        .slug                       → event slug
    .featured_events[]              → Highlighted events
```

---

## 5. Paginated Discover API (`api.luma.com/discover/get-paginated-events`)

Used for lazy-loading events under categories or locations.

**Request Query Parameters:**
- `category_id`: category API ID (e.g. `cat-tech`, `cat-family`)
- `city_id`: optional city ID
- `cursor`: pagination cursor from prior page

**Response:**
```json
{
  "entries": [
    {
      "api_id": "evt-...",
      "event": {
        "api_id": "evt-...",
        "slug": "...",
        "name": "...",
        "start_at": "..."
      },
      "hosts": [ ... ]
    }
  ],
  "has_more": true,
  "next_cursor": "eyJ..."
}
```

---

## Absent Fields & Schema Resilience

Every Django model (`Event`, `Host`) retains a `raw_json` JSONField containing the full unparsed payload from Luma. If Luma introduces new attributes or reshuffles sub-dictionaries, zero data is lost.
