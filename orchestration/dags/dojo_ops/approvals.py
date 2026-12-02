"""Pure logic for the approve_paid_users DAG.

Kept free of Airflow imports so it can be unit-tested with plain pytest
(see orchestration/tests). The DAG file only wires these functions together.

Flow: payments export (CSV dropped in an inbox folder) -> validate ->
approve each paid account in Supabase (profiles.approved = true) -> report.
"""
from __future__ import annotations

import csv
import json
import re
import shutil
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path

REQUIRED_COLUMNS = {"email", "amount", "currency", "status", "plan", "paid_at"}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class PaymentsFileMissing(Exception):
    """No export in the inbox: the payment provider's file is late."""


class PaymentsFileInvalid(Exception):
    """The export exists but cannot be trusted (schema or content errors)."""


@dataclass
class Payment:
    email: str
    amount: float
    currency: str
    plan: str
    paid_at: str


# ---------------------------------------------------------------- extract
def find_payment_files(inbox: Path) -> list[Path]:
    """Return the CSV exports waiting in the inbox, oldest name first."""
    files = sorted(p for p in inbox.glob("*.csv") if p.is_file())
    if not files:
        raise PaymentsFileMissing(
            f"No payments export found in {inbox}. The provider file arrived late "
            "(or did not arrive). Paid users stay on the 'pending approval' screen "
            "until it is loaded. Do NOT approve accounts by hand without the file."
        )
    return files


# --------------------------------------------------------------- validate
def validate_file(path: Path) -> list[Payment]:
    """Parse one export and return the trustworthy, de-duplicated paid rows.

    Fails the whole file (no partial approvals) when the header is wrong or
    any row is malformed: approving on bad data is worse than waiting.
    """
    with path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        header = {c.strip().lower() for c in (reader.fieldnames or [])}
        missing = REQUIRED_COLUMNS - header
        if missing:
            raise PaymentsFileInvalid(
                f"{path.name}: missing columns {sorted(missing)}; got {sorted(header)}"
            )
        rows = [{(k or "").strip().lower(): (v or "").strip() for k, v in r.items()} for r in reader]

    if not rows:
        raise PaymentsFileInvalid(f"{path.name}: file has a header but no rows")

    errors: list[str] = []
    paid: dict[str, Payment] = {}
    for i, r in enumerate(rows, start=2):  # line 1 is the header
        email = r["email"].lower()
        if not EMAIL_RE.match(email):
            errors.append(f"line {i}: invalid email {r['email']!r}")
            continue
        try:
            amount = float(r["amount"])
        except ValueError:
            errors.append(f"line {i}: amount {r['amount']!r} is not a number")
            continue
        if r["status"].lower() != "paid":
            continue  # refunded / failed / pending charges never grant access
        if amount <= 0:
            errors.append(f"line {i}: paid row with amount {amount}")
            continue
        # idempotent: the same customer twice in one export = one approval
        paid[email] = Payment(email, amount, r["currency"].upper(), r["plan"] or "pro", r["paid_at"])

    if errors:
        raise PaymentsFileInvalid(f"{path.name}: {len(errors)} bad row(s): " + "; ".join(errors[:5]))
    return list(paid.values())


# ---------------------------------------------------------------- approve
class SupabaseProfiles:
    """Tiny PostgREST client for public.profiles using the service-role key.

    The service role bypasses RLS, which is exactly why it must live only in
    the orchestrator's environment (.env), never in the static front-end.
    """

    def __init__(self, url: str, service_key: str, session=None, timeout: int = 15):
        import requests  # local import keeps the module importable without it

        self.base = url.rstrip("/") + "/rest/v1/profiles"
        self.s = session or requests.Session()
        self.timeout = timeout
        self.headers = {
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
            "Content-Type": "application/json",
        }

    def get(self, email: str) -> dict | None:
        r = self.s.get(
            self.base,
            params={"email": f"eq.{email}", "select": "user_id,email,approved,plan"},
            headers=self.headers,
            timeout=self.timeout,
        )
        r.raise_for_status()
        data = r.json()
        return data[0] if data else None

    def approve(self, email: str, plan: str) -> None:
        r = self.s.patch(
            self.base,
            params={"email": f"eq.{email}"},
            headers={**self.headers, "Prefer": "return=minimal"},
            data=json.dumps({
                "approved": True,
                "plan": plan,
                "approved_at": datetime.now(timezone.utc).isoformat(),
            }),
            timeout=self.timeout,
        )
        r.raise_for_status()


def approve_payments(payments: list[Payment], client: SupabaseProfiles | None) -> dict:
    """Approve each paid account. Safe to re-run: already-approved = skipped.

    client=None means DRY RUN (no Supabase credentials): it only logs what it
    would do, so the demo works offline.
    """
    summary = {"approved": [], "already_approved": [], "not_signed_up": [], "dry_run": client is None}
    for p in payments:
        if client is None:
            summary["approved"].append(p.email)
            continue
        profile = client.get(p.email)
        if profile is None:
            # paid but never created an account: nothing to approve yet
            summary["not_signed_up"].append(p.email)
        elif profile.get("approved"):
            summary["already_approved"].append(p.email)
        else:
            client.approve(p.email, p.plan)
            summary["approved"].append(p.email)
    return summary


# ----------------------------------------------------------------- report
def archive(path: Path, dest_dir: Path) -> Path:
    """Move a processed export out of the inbox so it is never applied twice."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = dest_dir / f"{path.stem}.{stamp}{path.suffix}"
    shutil.move(str(path), target)
    return target


def write_report(summary: dict, payments: list[Payment], reports_dir: Path) -> Path:
    reports_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = reports_dir / f"approvals_{stamp}.json"
    out.write_text(json.dumps({**summary, "payments": [asdict(p) for p in payments]}, indent=2))
    return out
