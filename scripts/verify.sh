#!/usr/bin/env bash
set -euo pipefail

PYTHON_BIN="${PYTHON_BIN:-python}"
RUFF_BIN="${RUFF_BIN:-ruff}"

"$PYTHON_BIN" manage.py check
"$PYTHON_BIN" manage.py makemigrations --check --dry-run
"$PYTHON_BIN" -m pytest
"$PYTHON_BIN" scripts/check_secrets.py

if ! command -v "$RUFF_BIN" >/dev/null 2>&1 && [[ ! -x "$RUFF_BIN" ]]; then
  echo "ruff is required for verification; install it from requirements.txt." >&2
  exit 1
fi

if [[ -n "${RUFF_FILES:-}" ]]; then
  read -r -a changed_python_files <<< "$RUFF_FILES"
else
  mapfile -t changed_python_files < <(
    {
      git -c core.autocrlf=true diff --name-only HEAD
      git ls-files --others --exclude-standard
    } | sort -u | grep -E '\.py$' || true
  )
fi
if ((${#changed_python_files[@]})); then
  "$RUFF_BIN" check --select E4,E7,E9,F --per-file-ignores 'config/settings.py:E402' --per-file-ignores 'scratch/*:E402' "${changed_python_files[@]}"
else
  echo "Ruff: no changed Python files to check."
fi
