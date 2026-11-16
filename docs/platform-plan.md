# Luma Promotion Platform: Product Plan

Nov 16, 2026

The plan holds up with four changes: publish through Meta's official Instagram API instead of headless-browser logins, add a content-rights and consent check before anything is posted, scope every permission to an individual Instagram page, and give non-programmers a setup wizard and plain-language status instead of logs. This document extends the crawler spec and replaces its UI plan.

## Gaps in the current plan

Twelve things the plan does not yet cover. The first three can stop the project, so settle them before building the posting side.

| # | Gap | Why it matters | Fix in this plan |
| --- | --- | --- | --- |
| 1 | Headless-browser Instagram logins | Automating logins breaks Instagram's rules and invites account restrictions, login checkpoints and 2FA loops that a script cannot clear | Official Instagram API only (see Instagram publishing) |
| 2 | Rights to the content | Cover images and descriptions belong to the event hosts. Reposting them on a promotional page can draw copyright complaints and hurt the pages | Post an original graphic made from event facts, credit the host, link to the Luma page, keep a per-host opt-out list |
| 3 | Who owns each Instagram page | If the page owners are other people, Meta treats your app as serving third parties, which needs app review | Decide ownership now; the onboarding wizard records it per page |
| 4 | Events change after approval | An approved post can go out for an event that was cancelled, moved or sold out | Re-check the event just before publishing; hold the post automatically if key fields changed |
| 5 | Quality and safety filters | A bulk scrape will include spam, scams and unsuitable events | Blocklist keywords, minimum-completeness rules, and a reject reason that feeds the filters |
| 6 | Category routing | Events do not map cleanly to one category | Rule-based routing with suggestions, multi-page routing, and a manual override |
| 7 | Duplicate and over-posting | One event can match several pages, and pages can be flooded after a big crawl | Per-page daily cap, minimum gap between posts, cross-page dedupe |
| 8 | Failure handling | Tokens expire every 60 days, images get rejected, posts fail halfway | Alerts, plain-language errors, safe retry rules, token expiry warnings |
| 9 | Audit trail | With many approvers, nobody can say who approved what | Immutable audit log on every approval, edit and publish |
| 10 | Tagging hosts | A mention notifies the person and a wrong handle tags a stranger | Tagging off by default; only verified handles, with a human check |
| 11 | No feedback loop | The team cannot see what works | Pull post insights into a per-page analytics view |
| 12 | Operations | Secrets, backups and monitoring are unplanned | Encrypted token storage, nightly database backup, health checks and an uptime alert |

## Instagram publishing

Use Meta's official Instagram Content Publishing API and drop the headless-browser idea. Logging in to many Instagram accounts through scripted browsers is against Instagram's rules, tends to end in restricted or banned pages, and fails whenever Instagram asks for a checkpoint or a 2FA code. This plan does not include it. The API gives the same result, publishing images and carousels to each page on a schedule, and it is built for this job.

**Two ways to connect an account**

| | Instagram API with Instagram Login | Instagram API with Facebook Login |
| --- | --- | --- |
| Facebook Page needed | No | Yes, linked to the Instagram account |
| Token type | Instagram User access token | Facebook User or Page token |
| Publishing permission | `instagram_business_content_publish` (plus `instagram_business_basic`) | `instagram_content_publish` (plus `pages_read_engagement`) |
| Fit here | **Recommended**, fewer moving parts per page | Only if a page already runs through a Facebook Page |

**What the API requires**

- **Account type:** a Business or Creator account. Personal accounts cannot publish through the API, so the onboarding wizard must check the account type at connection and explain how to switch.
- **Meta app:** one Meta developer app, owned by you. If every Instagram page is owned or managed by your own team, tokens can be generated from the app dashboard without app review. If the page owners are other people or organisations, the app needs Advanced Access, which means Meta app review and business verification, and often takes weeks. This is the decision gap 3 refers to.
- **Publishing flow:** two steps. Create a media container with the image address, wait until its status is ready, then publish it. The image must be a JPEG under 8 MB at a public URL that Meta's servers can fetch, so generated images are stored on a public path of your own.
- **Captions and extras:** captions up to 2,200 characters (confirm the current figure in Meta's reference). Image posts support alt text. Mentioning a user in the caption works, but link and poll stickers do not, and links in captions are not clickable, so use the page's bio link.
- **No built-in scheduling:** the API publishes immediately, so the platform keeps its own scheduler.
- **Publishing cap:** Meta's reference states 50 posts per account per rolling 24 hours, while some third-party guides report 25. Do not rely on either. Query the `content_publishing_limit` endpoint for each account before every publish. The platform's own per-page caps will be far lower.
- **Tokens:** long-lived tokens last 60 days and can be refreshed before they expire. Run a daily refresh job, warn page managers 14 days before expiry, store tokens encrypted, and give a one-click Reconnect button when one dies.

**Fallback for pages that cannot use the API:** assisted posting. The platform prepares the image and caption, an approver downloads them from the UI, and a person posts from the Instagram app or Meta Business Suite. The approval trail still works, so these pages stay in the system with a "manual publish" flag.

## Categories and routing

Every new or changed event passes through a routing step that decides which Instagram pages, if any, should get a draft post. Page managers control the rules from the UI, with no code.

1. **Eligibility check.** The event must be in the future, inside the page's lead-time window (for example 3 to 21 days ahead), in the page's geography, complete (title, date, image, Luma link), not on the keyword blocklist, and not from a host on the opt-out list. Anything else is logged as `skipped` with the reason.
2. **Category scoring.** Each event gets a score per category from three signals: Luma's own categories and tags on the event, keywords in the title and description, and the host's usual category learned from their past events. Weights are editable in the UI.
3. **Decision bands.** A score above the high threshold routes the event automatically to the pages that carry that category. A score in the middle band goes to a **Needs review** list. A low score leaves the event uncategorised, visible in its own list.
4. **Page limits.** An event is routed to at most 2 pages by default (a setting), each page gets its own caption variant, and an event is never drafted twice for the same page. Recurring series can be set to post only the first occurrence or every occurrence.
5. **Draft creation.** Each routed event becomes a draft post for that page, in the approval queue.

**Rule builder for non-programmers.** A rule is a plain form: *if category is any of [chips] or text contains any of [chips], and city is in [chips], and text does not contain [chips], then send to [page]*. Each rule has a **Test** button that shows how many events from the last crawl it would match and lists the first 20, before anything is saved.

**Learning from rejections.** When an approver rejects a draft, they pick a reason: wrong category, low quality, duplicate, wrong location, host asked not to be promoted, or other. The platform watches the reasons and suggests changes, for example "8 drafts containing 'webinar' were rejected on the Tech page, add it as an exclusion?", applied with one click and recorded in the audit log.

**Optional classifier.** A language model can suggest a category for events that land in the review band, shown as a suggestion with its reasoning. A person still confirms it, and nothing is auto-published on the model's say-so.

## Post creation and scheduling

Each draft is a ready-to-publish post: an image, a caption, alt text and a time slot. Approvers see exactly what will go out, and can change any part of it.

- **Original graphic, not the host's cover image.** Each page has an image template (logo, colours, fonts, layout) that is filled with the event's title, date, time, city, venue and host name, and rendered to a 4:5 portrait JPEG (1080 by 1350 pixels). A headless browser or an image library can do the rendering, since this is only drawing the platform's own graphics. Using the host's cover image is a per-host option that is off unless that host has given permission, which the host record tracks.
- **Caption templates per page** with fields such as `{title}`, `{date}`, `{time}`, `{city}`, `{venue}`, `{host}` and a short hashtag set per category. Each template has a live preview and a length counter against the 2,200-character limit. The host's Instagram handle is added only when it is marked verified and tagging is switched on for that page.
- **Bio-link page.** Captions cannot carry clickable links, so the platform serves a simple public page per Instagram page, listing its upcoming events with their Luma links. Page managers put that address in the profile's bio, and captions say "link in bio".
- **Weekly roundup carousel.** A one-click draft that bundles up to 10 upcoming events for a page into a single carousel post, for example "This week in Bengaluru tech".
- **Alt text** is generated from the event facts and can be edited.

**Scheduling**

| Setting | Default | Notes |
| --- | --- | --- |
| Time zone | Asia/Kolkata | Per page |
| Posting windows | 11:00 to 13:00 and 18:00 to 21:00 | Editable; the scheduler places approved posts into free slots |
| Posts per day | 2 | Per page, far below Meta's cap |
| Minimum gap | 3 hours | Between posts on the same page |
| Earliest and latest lead time | 3 to 21 days before the event | A post is never scheduled after the event starts |

Approved posts wait in the schedule until their slot. Approvers can pick a time, choose **Post now**, or drag a post to another slot on the calendar view.

**Pre-publish check** runs a minute before each post goes out: the event still exists and its title, date and venue match what was approved; the host has not opted out; the token is valid; the image address responds; and the account's remaining publishing allowance, read from Meta, is above zero. If any check fails, the post moves to **Held** with a plain-language reason, and the page's managers are notified.

## Approval workflow

No post reaches Instagram without a person approving it in the UI. Every post is in exactly one state, and every change of state is written to the audit log with who, when and why.

| State | Entered when | Moves to | Who can move it |
| --- | --- | --- | --- |
| Draft | Routing creates it | In review | The system, automatically |
| In review | The draft is complete and waiting | Approved, Rejected, or back to Draft with changes requested | Approver for that page |
| Approved | An approver accepts it | Scheduled, or Rejected | The system schedules it; the approver can reopen it |
| Scheduled | A slot is assigned | Publishing, Held, Cancelled | The system; approvers can move or cancel it |
| Publishing | The slot arrives and the pre-publish check passes | Published or Failed | The system |
| Published | Instagram confirms the post | Final | Nobody; the post link and ID are stored |
| Held | A pre-publish check fails, or the event changed | In review (re-approval), Cancelled | Approver or page manager |
| Failed | Publishing errored after retries | Scheduled (retry) or Cancelled | Page manager |
| Rejected | An approver declines it, with a reason | Final, or reopened to Draft | Approver can reopen |
| Expired | The event started, or the lead-time window closed | Final | The system |

**Rules**

- **Edits reset approval.** If someone changes the caption, image or time of an approved post, it returns to In review, unless the editor is also allowed to approve on that page.
- **Optional four-eyes.** A page can require that the person who edited a post is not the one who approves it, or require two approvals.
- **Changed events are caught.** A re-crawl that changes an approved event's title, date, venue or status moves its posts to Held and notifies the approvers.
- **No double posts.** The system records the media container ID before it publishes. If the publish call times out, it checks the account's recent posts before retrying, so one approval produces one post.
- **Retries.** Temporary errors retry up to three times, after 5, 15 and 60 minutes. Permanent errors (an expired token, a rejected image, a reached cap) go straight to Failed with a plain explanation and the fix, such as a Reconnect button.
- **Bulk review.** Approvers can open a queue of drafts one after another, approve or reject with one keypress or tap, and approve a selected set at once after the preview.
- **Reminders.** A daily digest lists drafts waiting longer than a day, with the earliest event date first.

## Roles and permissions

Access has two layers. **Global roles** cover the whole platform (Admin, Scraper Operator). **Page roles** are assigned per Instagram page, so one person can be an Approver on the Tech page, a Page Manager on the Cooking page, and have no access to the rest. Admin can do everything on every page.

| Capability | Admin | Scraper Operator | Page Manager | Approver | Editor | Viewer |
| --- | --- | --- | --- | --- | --- | --- |
| Manage users, roles and invitations | Yes | No | Invite to own pages | No | No | No |
| Connect or reconnect an Instagram account | Yes | No | Own pages | No | No | No |
| Run, pause and schedule the scraper | Yes | Yes | No | No | No | No |
| Submit missed URLs | Yes | Yes | Yes | No | No | No |
| Browse events and hosts | Yes | Yes | Yes | Yes | Yes | Yes |
| Edit routing rules, templates, schedule and caps | Yes | No | Own pages | No | No | No |
| Create and edit drafts | Yes | No | Own pages | Own pages | Own pages | No |
| Approve or reject posts | Yes | No | Own pages | Own pages | No | No |
| Post now, move or cancel scheduled posts | Yes | No | Own pages | Own pages | No | No |
| Mark a host as opted out | Yes | Yes | Own pages | No | No | No |
| View analytics | Yes | Yes | Own pages | Own pages | Own pages | Own pages |
| View the audit log | Yes | No | Own pages | No | No | No |
| Proxies, system settings, backups | Yes | No | No | No | No | No |

**Security rules**

- **Invitations only.** Users join by an email invitation with an expiring link and a role chosen by the inviter. No public sign-up.
- **Two-factor sign-in** is required for Admin and Page Manager, and offered to everyone else.
- **Tokens stay server-side.** Instagram tokens are stored encrypted and are never shown in the UI after connection, not even to Admin. Only the connection status and expiry date are visible.
- **Offboarding.** Removing a user ends their sessions at once. Removing a Page Manager prompts the Admin to confirm that the page still has a manager.
- **Everything is logged:** sign-ins, role changes, approvals, edits, connection changes and exports, with the user and time.
- **Implementation note:** keep page roles in a `PageMembership` table (user, page, role) and route every check through one function, `can(user, action, page)`, used by views, templates and exports alike. Django groups handle the two global roles.

## Scraper scheduling and run control

The scraper runs on a schedule that anyone with the right role can change from the UI, so no one has to edit a crontab. Today's setup uses a cron entry inside WSL on a Windows machine, which only works while that machine is awake. Move the scheduler, the scraper and the 15-minute publisher to an always-on server before going live.

**Run profiles.** Each profile is a named preset with its own schedule:

| Profile | What it does | Suggested schedule |
| --- | --- | --- |
| Full sweep | Discover from the seeds, sweep every host's calendar and profile, fetch new event pages | Twice weekly, for example Tuesday and Friday at 02:00 IST |
| Quick refresh | Re-fetch pages of upcoming events only (the existing `event_pages` mode) and catch cancellations and changes | Daily |
| Host catch-up | Sweep hosts whose past events are incomplete or never swept | Weekly |
| Manual queue | Process only submitted URLs and retries | On demand, and after every submission |

The schedule editor shows the next five run times, so the person can check them before saving. Schedules are stored in the database and read by a scheduler process, either a database-backed Celery beat or a small loop over a `Schedule` table.

**Run lifecycle:** Queued, Running, Paused, then Completed, Failed or Stopped. The controls are Start now, Pause, Resume and Stop. A new run will not start while another is active, and a run has a maximum duration (a setting) after which it stops cleanly.

**Live progress** on the run page: pages fetched, events new and changed, hosts discovered, queue remaining, current request rate, errors, blocks, and an estimated finish time.

**Scope settings.** The region the crawler covers (India today) is a setting with countries, cities and categories to include, not a code change.

**Guard rails**

- The crawler pauses itself on repeated 403 or 429 responses and shows the reason on the Dashboard. It does not retry through other proxies.
- An email goes to Admin when a run fails or pauses itself.
- A run report is emailed to Admin and Scraper Operators when a run finishes: new and changed events, how many were routed to each page, drafts created, events left uncategorised, and errors.

**Data quality page.** A page lists problems the crawler can fix, each with a button: events with no description, malformed or duplicate URL targets, hosts never swept, and events missing coordinates. This replaces chasing them by hand, such as the seven events with blank descriptions.

## Features for non-programmers

The test for every screen is whether a page manager with no technical background can use it without help. These features are added to the plan for that reason.

**Getting started**

- **Setup wizard per Instagram page.** Steps: name the page and pick its categories, connect the account (the wizard checks that it is a Business or Creator account and explains how to switch if not), choose a template, set posting windows and caps, review the first routed events, and finish in Practice mode.
- **Practice mode.** Every page starts in Practice mode: the whole pipeline runs, but "publish" only writes to a log and shows what would have gone out. An Admin or Page Manager switches the page to Live when satisfied.
- **Clone a page's setup** to create a new page from an existing one, then change what differs.

**Understanding what is happening**

- **"Needs your attention" inbox** on the home screen, ranked by urgency: drafts waiting, tokens expiring, posts held or failed, uncategorised events, hosts to verify.
- **Traffic lights** for the scraper, each Instagram connection and the scheduler, each with a one-line plain explanation and the fix button when red.
- **Plain-language errors.** No stack traces in the UI. Every failure says what happened, what it affects, and what to click. Technical detail sits behind a "Show details" link and in a downloadable diagnostics file for whoever supports the system.
- **Phone-style preview** of each post and of the page's grid, so approvers see what followers will see.

**Working faster**

- **Calendar view** of scheduled posts per page, with empty days highlighted, drag to reschedule.
- **Mobile-first approval screen**, with email or chat notifications (Slack or Telegram, optional) that link straight to the draft. Sign-in is still required.
- **Spotlight an event** to push it to the front of a page's queue, or **pin** a host whose events always deserve a post.
- **Saved filters and one-click exports** to CSV or Excel on every list.
- **Host verification task.** A short checklist screen shows the host's Luma profile beside their claimed Instagram profile, with a box to confirm "this account belongs to the host". The platform records who confirmed and when, and only then allows tagging.

**Safety nets**

- **Emergency stop.** A visible button, for Admin and Page Managers, that pauses all publishing (every page, or one page) immediately.
- **Versioned settings with Revert.** Rules, templates and schedules keep a history, with a one-click return to an earlier version.
- **Undo for bulk actions** such as bulk approve or bulk reject, for 10 minutes.
- **Help built in.** Tooltips on every setting, a short glossary, and a guided tour on first sign-in.

**Learning what works**

- **Per-page analytics** from Instagram's insights: reach, likes, saves and which categories and times perform best. A weekly email summarises it for each page's managers.
- **Caption language per page**, so a page can post in English, Hindi or both.

## UI plan

One Django project serves the whole UI with templates and HTMX, in five areas: Home, Scraper, Data, Instagram pages and Admin. This section replaces the UI plan in the crawler spec. Role letters in the tables: **A** Admin, **O** Scraper Operator, **M** Page Manager, **R** Approver, **E** Editor, **V** Viewer. The menu and every list show only what the signed-in person's roles allow.

**Shell (on every screen)**

- **Left menu** grouped by area, with the Instagram pages listed under their own heading.
- **Page switcher** at the top, to move between Instagram pages; Admin also gets "All pages".
- **Global search** across events, hosts and posts, limited to what the user may see.
- **Notification bell** with the same items as the Home inbox, **Emergency stop** button for those allowed to use it, and a user menu with account, security and sign-out.
- **Mode badge** on each page: Practice or Live. Breadcrumbs, empty-state hints that say what to do next, and a layout that works on a phone.

**Home**

| Page | Path | What it shows and does | Roles |
| --- | --- | --- | --- |
| Home | `/` | "Needs your attention" inbox; traffic lights for the scraper, scheduler and each page's connection; this week's counts (events found, drafts, approved, published); next scheduled run and next five posts | All, filtered to their pages |

**Scraper**

| Page | Path | What it shows and does | Roles |
| --- | --- | --- | --- |
| Runs | `/scraper/runs/` | History with status, profile, duration and counts; Start now | A, O |
| Run detail | `/scraper/runs/<id>/` | Live progress, request rate, errors and blocks, estimated finish; Pause, Resume, Stop; plain-language log; final report with links to new events | A, O |
| Schedules | `/scraper/schedules/` | Run profiles, schedule editor with next-five preview, enable or disable, maximum runtime | A, O |
| Scope | `/scraper/scope/` | Countries, cities and categories to include; request-rate limits (editable by Admin only) | A, O |
| Submit URLs | `/scraper/submit/` | Type dropdown plus URL, bulk box and CSV upload, submission statuses and the type-mismatch resubmit | A, O, M |
| Queue | `/scraper/queue/` | Frontier list filtered by status, kind and source; Retry, Cancel, Bump priority | A, O |
| Data quality | `/scraper/quality/` | Missing descriptions, malformed or duplicate targets, hosts never swept, events missing coordinates, each with a fix button | A, O |
| Proxies | `/scraper/proxies/` | Score, status and cooldown per proxy, CSV upload, the proxy on/off switch with a reliability notice | A |

**Data**

| Page | Path | What it shows and does | Roles |
| --- | --- | --- | --- |
| Events | `/events/` | Filters for date range, city, category, host, free or paid, discovery route, routed or not; text search; column chooser; export to CSV or Excel | All |
| Event detail | `/events/<id>/` | Every captured field, hosts with roles, posts made from the event per page with status, change history; raw data for A and O; actions: draft a post for a page, never promote, spotlight | All view; actions by role |
| Needs review | `/events/review/` | Events in the middle scoring band or uncategorised: assign a category or page, or dismiss | A, M, R |
| Hosts | `/hosts/` | Filters for kind, Instagram status (none, unverified, verified), sweep completeness, opted out; sort by yield | All |
| Host detail | `/hosts/<id>/` | Profile, past and upcoming events, sweep status with Re-sweep buttons (A, O), Instagram handle and verification, cover-image permission, opt-out, posts that mentioned them | All view; actions by role |
| Verify hosts | `/hosts/verify/` | Checklist of unverified handles with the Luma profile beside the Instagram profile and a confirm box | A, M |
| Categories | `/categories/` | Category list with keywords, score weights and thresholds | A edit, M view |

**Instagram pages**

| Page | Path | What it shows and does | Roles |
| --- | --- | --- | --- |
| Pages | `/pages/` | One card per page: Practice, Live or Paused, token expiry, drafts waiting, next post; Add page opens the setup wizard | A, M |
| Page overview | `/pages/<slug>/` | Health, queue counts, recent posts, shortcuts | Page roles |
| Review queue | `/pages/<slug>/review/` | Drafts awaiting approval; one-by-one mode with keyboard keys and swipes; bulk approve with preview; filters | A, M, R |
| Post | `/posts/<id>/` | Phone preview, image and caption editor, alt text, time; what the event looked like when drafted against how it looks now; state history; team comments; approve or reject with a reason | A, M, R, E edit; V view |
| Calendar | `/pages/<slug>/calendar/` | Scheduled posts by day, gaps highlighted, drag to reschedule | Page roles |
| All posts | `/pages/<slug>/posts/` | Every post by state, with a link to the live Instagram post | Page roles |
| Routing rules | `/pages/<slug>/rules/` | Rule builder with Test, suggestions from rejections, version history | A, M |
| Templates | `/pages/<slug>/templates/` | Image and caption editors with a sample-event preview, version history | A, M |
| Schedule and limits | `/pages/<slug>/schedule/` | Windows, daily cap, gap, lead time, time zone, caption language, approval rules, Practice or Live switch | A, M |
| Bio-link page | `/pages/<slug>/bio/` | Preview and on or off switch for the public events page | A, M |
| Connection | `/pages/<slug>/connection/` | Account status, token expiry, remaining publishing allowance, Reconnect, Disconnect | A, M |
| Team | `/pages/<slug>/team/` | Members and page roles, invite by email | A, M |
| Analytics | `/pages/<slug>/analytics/` | Reach, likes, saves, best times and categories, weekly summary settings | Page roles |
| Public events page | `/p/<slug>/` | Upcoming events with Luma links, for the bio link. No sign-in | Public |

**Admin**

| Page | Path | What it shows and does | Roles |
| --- | --- | --- | --- |
| Users | `/admin/users/` | All users, roles, last sign-in; invite, deactivate, reset 2FA | A |
| Audit log | `/admin/audit/` | Every sign-in, role change, approval, edit, connection change and export, filterable; the same log, limited to one page, appears for Page Managers | A, M own page |
| Blocklists and opt-outs | `/admin/blocklists/` | Global keyword blocklist, opted-out hosts, never-promote events | A, O, M opt-out only |
| Notifications | `/admin/notifications/` | Email and chat settings, digest times, who gets run reports | A |
| System settings | `/admin/settings/` | Meta app credentials (masked), retention periods, default caps and thresholds | A |
| Health | `/admin/health/` | Services, database size, queue delay, last backup, app version | A |
| Backups | `/admin/backups/` | Backup list, download, restore instructions | A |
| My account | `/account/` | Password, two-factor setup, active sessions, notification preferences | All |

**Build rules for the UI**

- Server-side pagination and indexed filters on every list.
- HTMX polling every 5 seconds only on Home, Run detail, Queue, Review queue and Submit URLs.
- Every destructive action asks for confirmation; deleting host data asks for a typed confirmation.
- Every form validates in plain language next to the field.
- Role checks run on the server for every request, not only in the menu.

## Data model additions

These models sit beside the crawler's models (`Event`, `Host`, `EventHost`, `CrawlTarget`, `CrawlRun` and the rest from the crawler spec). Field lists are a starting point for the coding agent.

| Model | Key fields | Notes |
| --- | --- | --- |
| `InstagramPage` | `name`, `slug`, `username`, `ig_user_id`, `account_type`, `status` (practice, live, paused), `timezone`, `language`, `daily_cap`, `min_gap_minutes`, `lead_min_days`, `lead_max_days`, `windows` JSON, `require_two_approvals`, `require_different_editor`, `manual_publish`, `tagging_enabled`, `bio_page_enabled` | One row per Instagram page. Replaces any single global Instagram setting |
| `InstagramCredential` | `page` (one-to-one), `access_token` (encrypted), `token_expires_at`, `last_refreshed_at`, `scopes`, `status`, `remaining_allowance` | Encrypted with a key from the environment (for example Fernet). Never returned by any view or API |
| `Category` and `PageCategory` | `name`, `slug`, `keywords` JSON, `weight` settings; the link table joins pages to categories | Categories are global, pages choose which they carry |
| `RoutingRule` | `page`, `name`, `conditions` JSON, `enabled` | Built by the rule form |
| `RoutingDecision` | `event`, `page`, `outcome` (routed, review, skipped), `score`, `reason`, `created_at` | Explains why an event did or did not get a draft |
| `Template` | `page`, `kind` (image, caption), `definition`, `is_active` | Image templates are HTML and CSS rendered to JPEG |
| `SettingsVersion` | `model`, `object_id`, `snapshot` JSON, `changed_by`, `changed_at` | Powers Revert for rules, templates and schedules |
| `Post` | `page`, `event` (null for roundups), `state`, `image_url`, `caption`, `alt_text`, `scheduled_for`, `event_snapshot` JSON, `event_hash`, `approved_by`, `approved_at`, `reject_reason`, `held_reason`, `error`, `container_id`, `ig_media_id`, `permalink`, `is_roundup` | Unique on page and event for single-event posts. Replaces the existing `InstagramPost` model |
| `PostEvent` | `post`, `event`, `position` | Events inside a roundup carousel |
| `PostComment` | `post`, `user`, `body`, `created_at` | Team discussion on a draft |
| `PostInsight` | `post`, `fetched_at`, `metrics` JSON | Reach, likes, saves and the rest, fetched on a schedule |
| `PageMembership` | `user`, `page`, `role` (manager, approver, editor, viewer) | Global roles use Django groups |
| `Invitation` | `email`, `role`, `page` (null for global), `token_hash`, `expires_at`, `accepted_at`, `invited_by` | Expiring invitation links |
| `AuditLog` | `user`, `action`, `object_type`, `object_id`, `page` (null), `detail` JSON, `ip`, `created_at` | Append-only; no edit or delete in the UI or the admin |
| `HostInstagram` | `host`, `handle`, `source`, `verified`, `verified_by`, `verified_at`, `note` | Replaces loose handle fields; tagging requires `verified` |
| `Schedule` | `profile`, `days`, `time`, `timezone`, `enabled`, `max_runtime_minutes`, `next_run_at` | Read by the scheduler process |
| `Notification` | `user`, `kind`, `payload` JSON, `read_at`, `sent_via` | Feeds the bell, the inbox and the digests |

Also add to `Host`: `opted_out`, `opted_out_at`, `opt_out_reason`, and `cover_image_permission` (none or granted). Add to `Event`: `spotlight` and `never_promote` flags.

**Migration warning.** The current project has 53 posts already scheduled in an `InstagramPost` queue and a 15-minute cron publisher. None of them went through approval. When moving to `Post`, convert every one of them to Draft, and disable the old cron entry before the new publisher is switched on, so nothing is published without approval.

**URL note.** Django's built-in admin moves to `/django-admin/`, for the developer only, so the platform's own Admin area can use `/admin/`. The built-in admin must never be used to edit `AuditLog` or credentials.

## Compliance, safety and risks

None of these is a reason to stop, but the first four need an owner's decision before any post goes live. This is not legal advice; the legal items should be checked with a lawyer who knows Indian data and copyright law.

| Risk | Why it matters | Mitigation or decision |
| --- | --- | --- |
| Luma's terms and robots.txt | Bulk collection may not be allowed, and the earlier research could not read robots.txt | Owner confirms against Luma's Terms of Service, honours robots.txt, and asks Luma whether an official data route or partnership exists |
| Host content and copyright | Cover images, descriptions and names belong to the hosts | Original graphics, credit and a link back, a one-click opt-out and takedown path, permission tracked per host |
| Hosts' personal data | Names, photos and social handles of individuals are personal data, and India's Digital Personal Data Protection Act may apply | Collect only what the public pages show, keep retention periods, offer deletion on request, name a contact for requests, get legal advice on purpose and notice |
| Page ownership and Meta approval | Serving pages owned by other people needs Advanced Access and app review | Decide ownership first; start with pages the team controls |
| Instagram's rules on automation | Repetitive promotional posting can get pages restricted even through the API | Official API only, low daily caps, varied captions, human approval on every post |
| Tagging people | A mention notifies the host, and a wrong handle tags a stranger | Off by default, verified handles only, per-page switch |
| Wrong or stale details | An approved post can be out of date by publishing time | Pre-publish re-check, "details may change, see Luma" line in captions, Luma link as the source of truth |
| Unsuitable events | Scams, adult events and spam appear in any large scrape | Keyword blocklist, minimum completeness, reject reasons that feed the filters |
| Leaked tokens | A leaked token gives control of a page | Encrypted storage, never shown in the UI, least-privilege permissions, quick Reconnect |
| Taken-over staff account | An attacker could approve posts | Two-factor sign-in for Admin and Page Managers, login throttling, audit log |
| Single machine failure | A sleeping laptop stops the schedule and a dead disk loses everything | Always-on server, nightly database backup, a restore test every quarter |
| Luma or Instagram change | Page structure or API versions change without notice | Schema-drift watch and auto-pause in the crawler, pinned Meta API version, visible failures |

**Decisions needed from the owner**

1. Does the team own every Instagram page, or will other people connect their own?
2. Which two or three categories launch first?
3. Where will the system run (a small cloud server is enough to start)?
4. Who is the first Admin, and which chat channel should notifications use?
5. Is a paid geocoding provider acceptable, given that the free public service refused the earlier requests?

## Phased roadmap

Eight phases, in order. Nothing is published to a real Instagram page until phase 6, and phases 1 to 5 can be tested with no Instagram account at all.

| Phase | Scope | Done when |
| --- | --- | --- |
| 0. Foundations and decisions | Answer the five owner decisions, confirm Luma's terms, move the system to an always-on server, fix the 7 blank descriptions and malformed targets, add the fixture-based parser tests from the crawler spec | Decisions recorded, the existing crawler runs on the server, parser tests pass |
| 1. Accounts and access | Users, invitations, global and page roles, two-factor sign-in, audit log, the UI shell and Home | An invited Approver sees only their own page, and the role-matrix tests pass |
| 2. Scraper control | Runs, run detail, schedules, scope, Submit URLs with types, queue, data quality, host sweeps by calendar and profile | A non-programmer schedules a twice-weekly run, pauses and resumes one, and submits a typed URL, all from the UI |
| 3. Routing and drafts | Categories, rules with Test, routing decisions, Needs review, image and caption templates, draft creation | A crawl creates drafts on the right pages, and a hand-checked sample of 50 events routes at the accuracy the owner sets |
| 4. Approval and Practice publishing | Review queue, post editor, calendar, scheduler, pre-publish check, Practice-mode publisher, the 53 old queued posts reset to Draft | One week of Practice mode with every publish attempt logged and none bypassing approval |
| 5. Hardening | Nightly backups with a tested restore, health page, alerts, emergency stop, token-expiry warnings, security review | A restore from backup works, and an expired token and a failed run each raise an alert |
| 6. Live pilot | One page connected through the official API, Live mode at one post per day, 10 reviewed posts | 10 posts published once each with no duplicates, a token refresh tested, and the emergency stop tested |
| 7. Roll-out | More pages and categories, verified-host tagging, bio-link pages, roundup carousels, analytics and weekly emails | Each new page's manager completes the setup wizard without help |

**Order of build inside the UI:** Submit URLs and Runs first (they unblock the scraper work), then the Review queue and Post editor, then everything else.
