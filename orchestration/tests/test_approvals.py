"""Unit tests for the approval logic (no Airflow, no network)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dags"))

from dojo_ops.approvals import (  # noqa: E402
    PaymentsFileInvalid,
    PaymentsFileMissing,
    approve_payments,
    archive,
    find_payment_files,
    validate_file,
)

HEADER = "email,amount,currency,status,plan,paid_at\n"


def write(tmp_path, name, body):
    p = tmp_path / name
    p.write_text(body, encoding="utf-8")
    return p


def test_empty_inbox_is_a_late_file(tmp_path):
    with pytest.raises(PaymentsFileMissing, match="arrived late"):
        find_payment_files(tmp_path)


def test_only_paid_rows_are_kept_and_deduplicated(tmp_path):
    f = write(tmp_path, "p.csv", HEADER
              + "Test_User@Example.com,49000,cop,paid,pro,2026-12-01T10:00:00Z\n"
              + "test_user@example.com,49000,COP,paid,pro,2026-12-01T10:05:00Z\n"
              + "other@example.com,49000,COP,refunded,pro,2026-12-01T10:00:00Z\n")
    rows = validate_file(f)
    assert [r.email for r in rows] == ["test_user@example.com"]
    assert rows[0].currency == "COP"


def test_wrong_schema_rejects_the_whole_file(tmp_path):
    f = write(tmp_path, "bad.csv", "mail,total,status\nx@y.com,abc,paid\n")
    with pytest.raises(PaymentsFileInvalid, match="missing columns"):
        validate_file(f)


def test_bad_row_rejects_the_whole_file(tmp_path):
    f = write(tmp_path, "bad.csv", HEADER + "not-an-email,abc,COP,paid,pro,2026-12-01\n")
    with pytest.raises(PaymentsFileInvalid, match="bad row"):
        validate_file(f)


class FakeProfiles:
    def __init__(self, rows):
        self.rows = rows
        self.approved = []

    def get(self, email):
        return self.rows.get(email)

    def approve(self, email, plan):
        self.rows[email]["approved"] = True
        self.approved.append(email)


def test_approval_is_idempotent_and_skips_unknown_users(tmp_path):
    f = write(tmp_path, "p.csv", HEADER
              + "new@example.com,1,COP,paid,pro,t\n"
              + "done@example.com,1,COP,paid,pro,t\n"
              + "ghost@example.com,1,COP,paid,pro,t\n")
    payments = validate_file(f)
    client = FakeProfiles({"new@example.com": {"approved": False}, "done@example.com": {"approved": True}})

    first = approve_payments(payments, client)
    assert first["approved"] == ["new@example.com"]
    assert first["already_approved"] == ["done@example.com"]
    assert first["not_signed_up"] == ["ghost@example.com"]

    second = approve_payments(payments, client)  # re-run = no new writes
    assert second["approved"] == []
    assert client.approved == ["new@example.com"]


def test_dry_run_writes_nothing(tmp_path):
    f = write(tmp_path, "p.csv", HEADER + "a@example.com,1,COP,paid,pro,t\n")
    summary = approve_payments(validate_file(f), None)
    assert summary["dry_run"] is True and summary["approved"] == ["a@example.com"]


def test_archive_moves_file_out_of_inbox(tmp_path):
    f = write(tmp_path, "p.csv", HEADER)
    target = archive(f, tmp_path / "processed")
    assert not f.exists() and target.exists()
