#!/usr/bin/env bash
# Simulate an incident.
#   ./scripts/break.sh late     -> the provider export never arrives (inbox empty)
#   ./scripts/break.sh corrupt  -> the export arrives with a broken schema/content
. "$(dirname "$0")/_env.sh"
MODE="${1:-late}"
rm -f "$INBOX"/*.csv
case "$MODE" in
  late)
    echo "💥 Inbox emptied: the payments export is LATE. Trigger the DAG -> check_inbox turns red." ;;
  corrupt)
    cat > "$INBOX/payments_$(date +%F).csv" <<CSV
mail,total,status
${TEST_USER_EMAIL},abc,paid
CSV
    echo "💥 Corrupt export written: wrong columns + non-numeric amount. validate_payments will reject it." ;;
  *) echo "usage: $0 [late|corrupt]"; exit 1 ;;
esac
