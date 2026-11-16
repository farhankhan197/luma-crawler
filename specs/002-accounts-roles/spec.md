# Spec 002: Accounts, roles, and audit log

Status: draft
Depends on: 001-baseline-safety

## Goal

Provide secure, invitation-based access to the Luma Promotion Platform, with clear global and page-level permissions, two-factor authentication, an auditable record of sensitive actions, and a shared UI shell for subsequent workflows.

## Requirements

- REQ-002-01 The platform must authenticate named users with secure password handling and must not allow public self-registration.
- REQ-002-02 An authorised administrator must be able to invite a user with a single-use, expiring invitation link; invitation secrets must be stored only as hashes.
- REQ-002-03 The platform must support global roles and Instagram-page-specific roles, and every protected operation must enforce the applicable permission server-side.
- REQ-002-04 Users must be able to enroll a time-based one-time password second factor and use it during sign-in; recovery must use single-use recovery codes stored in hashed form.
- REQ-002-05 Sensitive account, invitation, role, page-access, and security actions must create append-only audit records with actor, action, target, timestamp, and safe metadata.
- REQ-002-06 Users must be able to sign out, change their password, and view/update their own account details without gaining access to another user's data.
- REQ-002-07 The application must provide a responsive authenticated UI shell with navigation, current-user identity, accessible status feedback, and a usable sign-in/invitation flow.
- REQ-002-08 Tests must cover authentication, invitation expiry/reuse, role isolation, 2FA and recovery-code reuse, audit-log creation/immutability, and access control for every delivered page.
- REQ-002-09 The implementation must preserve existing crawler and event data, must not enable Instagram publishing, and must work in WSL and Linux.

## Acceptance criteria

- AC-002-01 (covers REQ-002-01, 06): Given an unauthenticated client, when it requests a protected route, then it is redirected to sign-in; valid credentials open only that user's session, logout invalidates it, and password changes invalidate prior credentials.
- AC-002-02 (covers REQ-002-02): Given a valid administrator, when they invite a user, then the recipient can accept once before expiry; expired, revoked, and reused links are rejected, and the raw token is absent from persistent storage and logs.
- AC-002-03 (covers REQ-002-03): Given two users with different global/page roles, when each attempts allowed and denied actions, then server-side checks enforce only the assigned permissions and page scope.
- AC-002-04 (covers REQ-002-04): Given an enrolled user, when signing in, then a valid TOTP or unused recovery code succeeds; invalid or reused codes fail; secrets and recovery codes are not stored in plaintext.
- AC-002-05 (covers REQ-002-05): Given a sensitive operation, when it succeeds or is denied, then the audit log records the configured event without credentials or tokens, and normal application code cannot alter or delete prior audit entries.
- AC-002-06 (covers REQ-002-07): Given an authenticated user, when they navigate the delivered shell pages on mobile or desktop, then the pages expose only permitted navigation/actions and provide accessible labels and feedback.
- AC-002-07 (covers REQ-002-08, 09): Given a clean test database and existing application migrations, when the verification suite runs, then all new security tests pass, existing crawler tests pass, and no event/crawl/post rows are lost or changed.

## Out of scope

- Instagram API connection, post creation, scheduling, approval, or live publishing.
- Scraper controls, event/host browsing, routing rules, and post workflows assigned to later specs.
- Social login, user self-registration, external identity providers, and public user profiles.

## Touches

- Django authentication configuration and account views/forms/templates.
- New account, invitation, page-membership, 2FA/recovery, and audit-log models/migrations as approved by the plan.
- URL routing, middleware/decorators, admin controls, static assets, and security tests.

## Open questions

- Which global roles and exact permission matrix should ship in the first version?
- Should 2FA be mandatory for every user immediately, or required for administrators first with a controlled rollout?
- Which Instagram Page model/source is authoritative before Spec 008 establishes real page connections?
- Which mail transport should send invitations, and should local development expose a console backend only?
- Are there additional platform-plan UI details not represented in the supplied development-plan excerpt? The exported `docs/platform-plan.md` is still missing.
