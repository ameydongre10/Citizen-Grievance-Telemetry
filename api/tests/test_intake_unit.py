"""Unit tests verifying advisory lock and transactional clustering calls."""

import uuid
from datetime import UTC, datetime

from app.domain.enums import Category, WorkflowStatus
from app.services.intake import CATEGORY_LOCK_IDS, submit_complaint_in_transaction


class _FakeResult:
    def __init__(self, first_val=None, all_vals=None):
        self._first = first_val
        self._all = all_vals or []

    def first(self):
        return self._first

    def all(self):
        return self._all


class _FakeSession:
    def __init__(self) -> None:
        self.executed_sql: list[tuple[str, dict | None]] = []
        self.added: list[object] = []

    def scalar(self, _stmt):
        return None

    def execute(self, stmt, params=None):
        sql = str(stmt)
        self.executed_sql.append((sql, params))
        return _FakeResult()

    def add(self, obj) -> None:
        self.added.append(obj)

    def flush(self) -> None:
        return None

    def get(self, _model, _pk):
        return None


def test_submit_complaint_acquires_pg_advisory_xact_lock() -> None:
    """submit_complaint_in_transaction acquires pg_advisory_xact_lock before querying candidates."""
    fake_session = _FakeSession()
    citizen_id = uuid.uuid4()
    fixed_now = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)

    result = submit_complaint_in_transaction(
        fake_session,  # type: ignore[arg-type]
        citizen_id=citizen_id,
        category=Category.GARBAGE,
        lat=26.45,
        lon=80.33,
        gps_accuracy_m=15.0,
        complaint_text="Garbage pile near market",
        idempotency_key="unit-lock-check-1",
        clock=lambda: fixed_now,
    )

    assert result.created is True
    assert result.incident.status == WorkflowStatus.SUBMITTED.value
    lock_calls = [
        (sql, params)
        for sql, params in fake_session.executed_sql
        if "pg_advisory_xact_lock" in sql
    ]
    assert len(lock_calls) == 1
    assert lock_calls[0][1] == {
        "ns": 1001,
        "cat_id": CATEGORY_LOCK_IDS[Category.GARBAGE],
    }
