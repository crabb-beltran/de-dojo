"""approve_paid_users — grants DE Dojo access to customers who already paid.

Before this DAG, approval was a manual step: the admin opened Supabase and set
profiles.approved = true by hand (docs/ACCOUNTS.md). If the admin was busy or
asleep, a paying customer stayed locked on the "pending approval" screen.

    check_inbox -> validate_payments -> approve_accounts -> archive_and_report

Failure modes this DAG makes visible (instead of silent):
  * the payment provider's export arrives late   -> check_inbox fails (red)
  * the export is malformed                       -> validate_payments fails,
                                                     file goes to /rejected,
                                                     NOTHING is approved
Re-running is safe: accounts that are already approved are skipped.
"""
from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta
from pathlib import Path

from airflow.decorators import dag, task

from dojo_ops.approvals import (
    PaymentsFileInvalid,
    SupabaseProfiles,
    Payment,
    approve_payments,
    archive,
    find_payment_files,
    validate_file,
    write_report,
)

log = logging.getLogger(__name__)

DATA = Path(os.environ.get("DOJO_DATA_DIR", "/opt/airflow/data"))
INBOX = DATA / "payments" / "inbox"
PROCESSED = DATA / "payments" / "processed"
REJECTED = DATA / "payments" / "rejected"
REPORTS = DATA / "reports"


def alert_on_failure(context):
    """Stand-in for Slack/email: one clear line the on-call engineer can act on."""
    ti = context["task_instance"]
    log.error(
        "ALERT: %s.%s failed (try %s). Users who paid may be blocked on the "
        "'pending approval' screen. Check the log, fix the input, then clear ONLY this task.",
        ti.dag_id, ti.task_id, ti.try_number,
    )


@dag(
    dag_id="approve_paid_users",
    description="Approve DE Dojo accounts that have a confirmed payment",
    schedule="0 * * * *",  # hourly: a customer waits at most one hour, not a whole day
    start_date=datetime(2026, 12, 1),
    catchup=False,
    max_active_runs=1,
    is_paused_upon_creation=True,
    default_args={
        "owner": "data-eng",
        "retries": 1,
        "retry_delay": timedelta(seconds=30),
        "on_failure_callback": alert_on_failure,
    },
    tags=["de-dojo", "access", "supabase"],
    doc_md=__doc__,
)
def approve_paid_users():
    @task
    def check_inbox() -> list[str]:
        files = find_payment_files(INBOX)  # raises PaymentsFileMissing -> red task
        log.info("Found %d export(s): %s", len(files), [f.name for f in files])
        return [str(f) for f in files]

    @task(retries=0)  # bad data will not fix itself on retry
    def validate_payments(files: list[str]) -> list[dict]:
        payments: list[dict] = []
        for f in map(Path, files):
            try:
                rows = validate_file(f)
            except PaymentsFileInvalid:
                moved = archive(f, REJECTED)
                log.error("Rejected %s -> %s (no account was approved)", f.name, moved)
                raise
            log.info("%s: %d valid paid row(s)", f.name, len(rows))
            payments += [vars(p) for p in rows]
        return payments

    @task
    def approve_accounts(payments: list[dict]) -> dict:
        url = os.environ.get("SUPABASE_URL", "").strip()
        key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
        client = SupabaseProfiles(url, key) if url and key else None
        if client is None:
            log.warning("SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY not set: DRY RUN, nothing is written")
        summary = approve_payments([Payment(**p) for p in payments], client)
        log.info(
            "approved=%s already_approved=%s not_signed_up=%s dry_run=%s",
            summary["approved"], summary["already_approved"], summary["not_signed_up"], summary["dry_run"],
        )
        return summary

    @task
    def archive_and_report(files: list[str], payments: list[dict], summary: dict) -> str:
        for f in map(Path, files):
            if f.exists():
                archive(f, PROCESSED)
        report = write_report(summary, [Payment(**p) for p in payments], REPORTS)
        log.info("Report written to %s", report)
        return str(report)

    files = check_inbox()
    payments = validate_payments(files)
    summary = approve_accounts(payments)
    archive_and_report(files, payments, summary)


approve_paid_users()
