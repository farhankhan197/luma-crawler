"""Spec 005 category/page seeding (REQ-005-01)."""
from io import StringIO

import pytest
from django.core.management import call_command

from accounts.models import InstagramPage
from lumacrawl.models import Category, PageCategory, RoutingConfig, Template


@pytest.mark.django_db
class TestSeedCategories:
    def _seed(self, *args):
        call_command("seed_categories", *args, stdout=StringIO())

    def test_seeds_categories_and_only_two_launch_pages(self):
        self._seed()
        assert Category.objects.count() >= 25
        assert set(Category.objects.filter(is_launch=True).values_list("slug", flat=True)) == {
            "tech", "ai", "cooking", "food-and-drink",
        }
        pages = InstagramPage.objects.order_by("slug")
        assert list(pages.values_list("name", flat=True)) == [
            "Cooking Events (placeholder)", "Tech Events (placeholder)",
        ]
        assert all(page.status == InstagramPage.STATUS_PRACTICE for page in pages)
        assert all(page.geography == ["IN"] for page in pages)

        mapping = {
            page.slug: set(page.page_categories.values_list("category__slug", flat=True))
            for page in pages
        }
        assert mapping["tech-events-placeholder"] == {"tech", "ai"}
        assert mapping["cooking-events-placeholder"] == {"cooking", "food-and-drink"}

    def test_creates_neutral_image_and_caption_templates(self):
        self._seed()
        assert Template.objects.filter(kind=Template.KIND_IMAGE, is_active=True).count() == 2
        assert Template.objects.filter(kind=Template.KIND_CAPTION, is_active=True).count() == 2
        for template in Template.objects.filter(kind=Template.KIND_IMAGE):
            assert "html" in template.definition and "css" in template.definition
            # Default graphics never pull the host cover image.
            assert "cover" not in str(template.definition).lower()
            assert "http" not in str(template.definition).lower()

    def test_is_idempotent(self):
        self._seed()
        counts = (
            Category.objects.count(), InstagramPage.objects.count(),
            PageCategory.objects.count(), Template.objects.count(),
        )
        self._seed()
        assert counts == (
            Category.objects.count(), InstagramPage.objects.count(),
            PageCategory.objects.count(), Template.objects.count(),
        )

    def test_dry_run_writes_nothing(self):
        self._seed("--dry-run")
        assert Category.objects.count() == 0
        assert InstagramPage.objects.count() == 0
        assert Template.objects.count() == 0
        assert RoutingConfig.objects.count() == 0

    def test_routing_config_is_a_singleton(self):
        self._seed()
        RoutingConfig.load()
        RoutingConfig.load()
        assert RoutingConfig.objects.count() == 1
