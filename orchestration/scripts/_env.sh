#!/usr/bin/env bash
# Shared helpers: load .env and resolve folders relative to orchestration/.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
[ -f "$ROOT/.env" ] && set -a && . "$ROOT/.env" && set +a
INBOX="$ROOT/data/payments/inbox"
TEST_USER_EMAIL="${TEST_USER_EMAIL:-test_user@example.com}"
mkdir -p "$INBOX"
