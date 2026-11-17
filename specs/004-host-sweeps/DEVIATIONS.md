# Spec 004 deviations

- robots.txt has no `User-agent: *` group, only a Googlebot group. None of the
  required routes are disallowed, so crawling continues under the normal polite
  settings. The document also advertises `https://sitemap.luma.com/sitemap.xml`,
  contrary to the earlier research note; this spec does not use the sitemap.
- Personal calendar HTML (`/calendar/<cal-id>`) redirects to the owner profile.
  Personal calendars are therefore swept through the calendar JSON API instead
  of fetching that HTML route.
- Category paging parameters were read from the page bundle, but the category
  page already supplied 15 events and the spec's paging requirement covers the
  two host routes, so category paging was not exercised live.
- The owner did not name specific hosts for the smoke fetches, so hosts were
  selected from the existing database as allowed by the spec's open question.

## Pending decisions

Record further implementation choices here as tasks are completed.
