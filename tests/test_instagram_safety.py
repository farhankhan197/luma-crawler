"""AC-001-02: the legacy publisher refuses every invocation without publishing."""

from unittest.mock import patch

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError


@pytest.mark.parametrize(
    "args",
    [[], ["--plan"], ["--publish"], ["--publish", "--dry-run"]],
)
@pytest.mark.django_db
def test_legacy_publisher_refuses_all_arguments(args):
    with (
        patch("requests.post") as http_post,
    ):
        with pytest.raises(CommandError, match="disabled"):
            call_command("run_instagram_posts", *args)

    http_post.assert_not_called()
