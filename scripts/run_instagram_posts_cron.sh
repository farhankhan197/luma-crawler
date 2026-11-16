#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="/mnt/c/Users/farha/code/luma_crawler"
PYTHON="/mnt/c/Python312/python.exe"
LOG_DIR="$PROJECT_DIR/logs"

mkdir -p "$LOG_DIR"
cd "$PROJECT_DIR"
"$PYTHON" manage.py run_instagram_posts --publish --posts-per-day 2 >> "$LOG_DIR/instagram_cron.log" 2>&1
