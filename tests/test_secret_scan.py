"""AC-001-09: token-like values fail the scanner, while the repository is clean."""

from pathlib import Path

from scripts.check_secrets import find_token_patterns, scan_tracked_files


def test_fake_instagram_token_is_detected():
    fake_token = "IGQV" + ("A" * 32)
    assert "instagram_user_token" in find_token_patterns(fake_token)


def test_fake_credential_assignment_is_detected():
    fake_assignment = "access_token=" + ("x" * 24)
    assert "credential_assignment" in find_token_patterns(fake_assignment)


def test_repository_has_no_token_like_strings():
    project_root = Path(__file__).resolve().parents[1]
    assert scan_tracked_files(project_root) == []
