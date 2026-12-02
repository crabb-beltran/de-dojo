#!/usr/bin/env bash
# Put the test account back on the 'pending approval' screen to replay the demo.
# Touches ONLY the row whose email = TEST_USER_EMAIL.
. "$(dirname "$0")/_env.sh"
: "${SUPABASE_URL:?set SUPABASE_URL in .env}"; : "${SUPABASE_SERVICE_ROLE_KEY:?set SUPABASE_SERVICE_ROLE_KEY in .env}"
curl -sS -X PATCH "${SUPABASE_URL%/}/rest/v1/profiles?email=eq.${TEST_USER_EMAIL}" \
  -H "apikey: ${SUPABASE_SERVICE_ROLE_KEY}" -H "Authorization: Bearer ${SUPABASE_SERVICE_ROLE_KEY}" \
  -H "Content-Type: application/json" -H "Prefer: return=representation" \
  -d '{"approved": false, "approved_at": null}' | sed 's/,/,\n/g'
echo; echo "🔒 ${TEST_USER_EMAIL} is pending again. Reload DE Dojo to see the lock screen."
