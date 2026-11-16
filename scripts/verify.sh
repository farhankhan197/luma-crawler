#!/usr/bin/env bash
set -euo pipefail

# Minimal project verification entry point. Spec 001 will add/configure the linter.
python manage.py check
python manage.py makemigrations --check --dry-run
python -m pytest

if command -v ruff >/dev/null 2>&1; then
  ruff check .
else
  echo "NOTE: ruff is not installed; lint is not configured yet (Spec 001)."
fi
