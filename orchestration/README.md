# Orchestration — automatic access approval with Apache Airflow

DE Dojo is restricted to **approved** accounts ([docs/ACCOUNTS.md](../docs/ACCOUNTS.md)).
Until now approval was a **manual step**: after a customer paid, the admin had to open
Supabase and set `profiles.approved = true` by hand. If the admin was busy, asleep or
travelling, a paying customer stayed locked on the *"pending approval"* screen.

This folder adds a small, production-shaped pipeline that removes that manual step:
an Airflow DAG reads the payment provider's export, validates it and approves the
matching accounts in Supabase — and, just as important, **fails loudly** when the
input is late or wrong instead of silently leaving customers locked out.

> Nothing in the web app changes: `index.html` already re-checks `profiles.approved`
> on every load, so a user approved by the DAG gets in on the next *"Revisar de nuevo"*.

## How it works

```mermaid
flowchart LR
    P[(Payment provider<br/>CSV export)] -->|drops file| I[/data/payments/inbox/]
    subgraph Airflow DAG: approve_paid_users  · hourly
      A[check_inbox] --> B[validate_payments]
      B --> C[approve_accounts]
      C --> D[archive_and_report]
    end
    I --> A
    B -- invalid file --> R[/rejected/ · nothing approved/]
    C -- PATCH profiles.approved=true<br/>service role, REST --> S[(Supabase<br/>public.profiles)]
    S --> W[DE Dojo web app<br/>lock screen re-checks approval]
    D --> PR[/processed/ + reports/approvals_*.json/]
    A -. failure .-> AL[[ALERT: users may be blocked]]
    B -. failure .-> AL
```

| Task | What it guarantees |
|---|---|
| `check_inbox` | Fails with a clear message if the export is **late** (empty inbox). Retries once. |
| `validate_payments` | Required columns, valid emails, numeric amounts, only `status = paid`, de-duplicated per email. **One bad row rejects the whole file** (moved to `rejected/`) — approving on bad data is worse than waiting. No retries: bad data does not fix itself. |
| `approve_accounts` | `PATCH /rest/v1/profiles?email=eq.<email>` with the service role. **Idempotent**: already-approved accounts are skipped, unknown emails are reported (`not_signed_up`). Without credentials it runs in **DRY RUN**. |
| `archive_and_report` | Moves the processed file out of the inbox (never applied twice) and writes a JSON report. |

Every task has an `on_failure_callback` that logs a single actionable **ALERT** line
(stand-in for Slack/email).

## Run it (WSL2 / Linux / macOS, Docker required)

```bash
cd orchestration
cp .env.example .env        # fill SUPABASE_URL + SUPABASE_SERVICE_ROLE_KEY + TEST_USER_EMAIL
make up                     # http://localhost:8080  (admin / admin)
make test                   # unit tests for the DAG logic (pytest, no Airflow needed)
```

~2 GB RAM, first start ~3 min (image pull). Stop with `make down`.

## Demo script (incident → fix), ~2 min

| Step | Command / action | What the audience sees |
|---|---|---|
| 0 | `make reset` | Test user back to **pending** in Supabase |
| 1 | Open DE Dojo, sign in as the test user | 🔒 *"pending approval"* screen — the customer paid but can't get in |
| 2 | `make break-late` then `make trigger` | `check_inbox` turns **red**; log: *"payments export ... arrived late"* + **ALERT** line |
| 3 | *(optional)* `make break-corrupt`, clear the task | `validate_payments` red, file moved to `rejected/`, nothing approved |
| 4 | `make fix` | The valid export arrives |
| 5 | Airflow UI → failed run → red task → **Clear** (downstream) | Only the failed part re-runs → all tasks **green** |
| 6 | Supabase → `profiles` | `approved = true`, `plan = pro`, `approved_at` filled |
| 7 | DE Dojo → **Revisar de nuevo** | ✅ the customer is in |

## Security notes

- The **service role key bypasses RLS**. It lives only in `orchestration/.env`
  (git-ignored), never in `index.html`, never in the repo, never on screen.
- `reset_test_user.sh` touches only the row whose email equals `TEST_USER_EMAIL`.
- The demo data is fake; no real customer data is used.

## Files

```
orchestration/
├── docker-compose.yaml          Airflow 2.10 (LocalExecutor) + Postgres
├── .env.example                 credentials template (copy to .env)
├── Makefile                     up · down · break-late · break-corrupt · fix · reset · trigger · test
├── dags/
│   ├── approve_paid_users.py    the DAG (TaskFlow API)
│   └── dojo_ops/approvals.py    pure logic: extract · validate · approve · archive
├── scripts/                     break.sh · fix.sh · reset_test_user.sh
├── data/payments/               inbox/ · processed/ · rejected/
└── tests/test_approvals.py      pytest (7 tests)
```
