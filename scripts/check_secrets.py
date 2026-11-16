"""Scan tracked files for common credential-shaped strings without printing values."""

import re
import subprocess
import sys
from pathlib import Path


TOKEN_PATTERNS = (
    ("instagram_user_token", re.compile(r"\bIGQV[A-Za-z0-9_-]{20,}\b")),
    ("meta_access_token", re.compile(r"\bEAA[A-Za-z0-9_-]{20,}\b")),
    ("google_access_token", re.compile(r"\bya29\.[A-Za-z0-9_-]{20,}\b")),
    ("openai_secret_key", re.compile(r"\bsk-[A-Za-z0-9_-]{24,}\b")),
    (
        "credential_assignment",
        re.compile(
            r"(?i)(?:access[_-]?token|api[_-]?key|client[_-]?secret)"
            r"[ \t]*[:=][ \t]*[\"']?[A-Za-z0-9_./+=-]{20,}"
        ),
    ),
)


def find_token_patterns(text):
    return [name for name, pattern in TOKEN_PATTERNS if pattern.search(text)]


def tracked_paths(root):
    result = subprocess.run(
        ["git", "ls-files", "-z"], cwd=root, capture_output=True, check=True
    )
    return [Path(item.decode("utf-8")) for item in result.stdout.split(b"\0") if item]


def scan_tracked_files(root):
    findings = []
    for relative_path in tracked_paths(root):
        path = root / relative_path
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for pattern_name in find_token_patterns(text):
            findings.append((relative_path.as_posix(), pattern_name))
    return findings


def main():
    root = Path(__file__).resolve().parents[1]
    try:
        findings = scan_tracked_files(root)
    except subprocess.CalledProcessError:
        print("Secret check requires a Git checkout.", file=sys.stderr)
        return 2
    if findings:
        for path, pattern_name in findings:
            print(f"Possible {pattern_name} in {path}", file=sys.stderr)
        return 1
    print("Secret check passed: no token-like strings in tracked files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
