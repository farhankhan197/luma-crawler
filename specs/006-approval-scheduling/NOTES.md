# Spec 006 notes

## Rejection path must match the Spec 005 record

The Spec 006 review/reject screen must record a rejection through the same
fields the Spec 005 acceptance cleanup used:

- set `Post.state = Post.STATE_REJECTED`
- store the required reason in `Post.reject_reason`
- write an append-only `post.rejected` audit entry with the reason, actor and
  page
- keep the Post row; never delete it

This keeps UI rejections and later automated or admin rejections consistent.
Add a test that rejects through the screen and asserts all four points above.
