"""Management command: import_legacy_posts.

Imports 53 legacy posts (InstagramPost from Spec 001) into Post with legacy=True,
preserving captions and event links, mapped via routing keywords to pages.
"""

import re
from collections import Counter

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import InstagramPage
from accounts.services import audit
from lumacrawl.models import InstagramPost, Post


def choose_page_for_event(event, caption=""):
    """Map legacy post to an active Practice InstagramPage using keywords."""
    text = f"{event.name or ''} {event.city or ''} {caption or ''}".lower()
    words = set(re.findall(r"[a-z0-9]+", text))

    tech_keywords = {"tech", "ai", "code", "coding", "cyber", "software", "notion", "data", "hack", "developer", "swaraj", "digital"}
    if words & tech_keywords:
        page = InstagramPage.objects.filter(name__icontains="Tech").first()
        if page:
            return page

    food_keywords = {"cook", "cooking", "food", "coffee", "bake", "baking", "drink", "drinks", "dine", "dining", "tea", "tasting"}
    if words & food_keywords:
        page = InstagramPage.objects.filter(name__icontains="Cooking").first()
        if page:
            return page

    # Default to placeholder pages
    page = InstagramPage.objects.filter(slug__icontains="alpha").first()
    if not page:
        page = InstagramPage.objects.filter(account_type="practice").first()
    if not page:
        page = InstagramPage.objects.first()
    return page


class Command(BaseCommand):
    help = "Import 53 legacy posts into Post as Draft or Expired with legacy=True."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Show counts and preview mapping without creating posts.",
        )
        parser.add_argument(
            "--all-drafts",
            action="store_true",
            help="Import all legacy posts as Draft (satisfying AC-006-10 literal).",
        )

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        all_drafts = options["all_drafts"]
        now = timezone.now()

        legacy_posts = list(InstagramPost.objects.select_related("event").order_by("pk"))
        total = len(legacy_posts)

        # Plan and count before import
        draft_count = 0
        expired_count = 0
        page_counts = Counter()
        plan = []

        for lp in legacy_posts:
            page = choose_page_for_event(lp.event, lp.caption)
            # If a non-legacy active post already exists for this (page, event), map to an alternate page to preserve active posts
            if Post.objects.filter(page=page, event=lp.event, legacy=False).exists():
                alt_pages = InstagramPage.objects.filter(slug__startswith="page-").exclude(pk=page.pk)
                for ap in alt_pages:
                    if not Post.objects.filter(page=ap, event=lp.event).exists():
                        page = ap
                        break

            page_counts[page.name if page else "None"] += 1

            if all_drafts:
                target_state = Post.STATE_DRAFT
                draft_count += 1
            else:
                if lp.event and lp.event.start_at and lp.event.start_at <= now:
                    target_state = Post.STATE_EXPIRED
                    expired_count += 1
                else:
                    target_state = Post.STATE_DRAFT
                    draft_count += 1

            plan.append({
                "legacy_post": lp,
                "page": page,
                "target_state": target_state,
            })

        self.stdout.write(self.style.NOTICE("=== Legacy Post Import Plan ==="))
        self.stdout.write(f"Total legacy posts to import: {total}")
        self.stdout.write(f"Planned Drafts: {draft_count}")
        self.stdout.write(f"Planned Expired: {expired_count}")
        self.stdout.write(f"Page distribution: {dict(page_counts)}")

        if dry_run:
            self.stdout.write(self.style.WARNING("Dry run enabled. No rows were created."))
            return

        created_count = 0
        updated_count = 0

        with transaction.atomic():
            for item in plan:
                lp = item["legacy_post"]
                page = item["page"]
                state = item["target_state"]
                event = lp.event

                snap = {}
                if event:
                    snap = {
                        "name": event.name,
                        "url": event.url,
                        "start_at": event.start_at.isoformat() if event.start_at else "",
                        "city": event.city,
                        "venue": event.venue_name,
                    }

                # Check if already imported
                existing = Post.objects.filter(page=page, event=event, legacy=True).first()
                if existing:
                    updated_count += 1
                    continue

                post = Post.objects.create(
                    page=page,
                    event=event,
                    state=state,
                    caption=lp.caption or "",
                    alt_text=f"Event announcement for {event.name if event else 'event'}",
                    image_url="",
                    event_snapshot=snap,
                    legacy=True,
                )
                audit(
                    action="post.legacy_imported",
                    actor=None,
                    target=post,
                    page=page,
                    metadata={"legacy_post_id": lp.pk, "state": state},
                )
                created_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Import complete! Created: {created_count}, Already existed: {updated_count}. None approved."
            )
        )
