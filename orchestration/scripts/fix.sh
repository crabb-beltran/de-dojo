#!/usr/bin/env bash
# The provider export finally arrives (valid). Then clear ONLY the failed task in Airflow.
. "$(dirname "$0")/_env.sh"
rm -f "$INBOX"/*.csv
F="$INBOX/payments_$(date +%F).csv"
cat > "$F" <<CSV
email,amount,currency,status,plan,paid_at
${TEST_USER_EMAIL},49000,COP,paid,pro,$(date -u +%FT%TZ)
refunded.user@example.com,49000,COP,refunded,pro,$(date -u +%FT%TZ)
CSV
echo "✅ Valid export delivered: $F"
echo "   Now in Airflow: open the failed run -> click the red task -> Clear (downstream)."
