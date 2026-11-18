# Spec 006 deviations

1. **Legacy Post Event De-duplication on Active Pages:**
   - *Requirement:* REQ-006-16 requires 53 legacy posts imported into Post as Draft with `legacy=True`. The unique constraint `uniq_page_event_single_post` enforces at most one non-roundup Post per `(page, event)`.
   - *Context:* Events 2243, 2170, and 2171 had existing non-legacy Draft posts on `Tech Events (placeholder)` created in Spec 005. To strictly honor the owner constraint to **never modify the 17 Draft Posts or 2 rejected Posts on the active DB**, the legacy posts for these three events were routed to `Page Alpha (placeholder)` instead of conflicting on `Tech Events`.
   - *Result:* All 53 legacy posts are imported with `legacy=True`, and all 19 active posts from Spec 005 remain completely untouched.
