"""Background filing job worker (FOR UPDATE SKIP LOCKED) and status sync sweep."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_engine
from app.domain.config import DEFAULT_RULES_CONFIG, DomainRulesConfig
from app.domain.enums import FilingStatus, WorkflowStatus
from app.domain.sla import default_utc_clock, ensure_utc
from app.models import Complaint, FilingJob, Incident, Ward
from app.services.media import resolve_writable_upload_dir
from app.services.portal_adapter import (
    ManualAssistedAdapter,
    MockPortalAdapter,
    PortalAdapter,
    PortalAutomationError,
    PortalJobContext,
)
from app.services.workflow import apply_incident_transition


def resolve_adapter(
    adapter_name: str, settings: Settings, config: DomainRulesConfig = DEFAULT_RULES_CONFIG
) -> PortalAdapter:
    """Instantiate the configured PortalAdapter without ever hitting real gov URLs."""
    bridge_shots = resolve_writable_upload_dir(settings.upload_dir) / "bridge"
    if adapter_name == "mock_portal" and settings.demo_mode:
        return MockPortalAdapter(
            base_url=settings.mock_portal_base_url,
            screenshot_dir=bridge_shots,
            demo_mode=settings.demo_mode,
            timeout_ms=config.playwright_timeout_ms,
        )
    return ManualAssistedAdapter()


def _build_job_context(session: Session, job: FilingJob) -> PortalJobContext:
    complaint = session.get(Complaint, job.complaint_id)
    incident = session.get(Incident, job.incident_id)
    if complaint is None or incident is None:
        raise RuntimeError(f"FilingJob {job.id} references missing complaint or incident")

    ward_name = "Unassigned"
    if incident.ward_id is not None:
        ward = session.get(Ward, incident.ward_id)
        if ward is not None:
            ward_name = ward.name

    coords = session.execute(
        text(
            "SELECT ST_Y(point::geometry) AS lat, ST_X(point::geometry) AS lng "
            "FROM complaints WHERE id = :cid"
        ),
        {"cid": complaint.id},
    ).first()
    lat = float(coords[0]) if coords else 0.0
    lng = float(coords[1]) if coords else 0.0

    return PortalJobContext(
        job_id=job.id,
        complaint_id=complaint.id,
        incident_id=incident.id,
        category=incident.category,
        ward_name=ward_name,
        description=complaint.text,
        lat=lat,
        lng=lng,
    )


def _sync_complaint_filing_status(
    session: Session, job: FilingJob, new_status: FilingStatus
) -> None:
    complaint = session.get(Complaint, job.complaint_id)
    if complaint is not None:
        complaint.filing_status = new_status.value


def process_next_filing_job(
    session: Session,
    *,
    adapter_override: PortalAdapter | None = None,
    job_id: object | None = None,
    clock: Callable[[], datetime] = default_utc_clock,
    settings: Settings | None = None,
    config: DomainRulesConfig = DEFAULT_RULES_CONFIG,
) -> FilingJob | None:
    """Lock one due FilingJob with FOR UPDATE SKIP LOCKED and execute it."""
    cfg_settings = settings or get_settings()
    now_utc = ensure_utc(clock())

    stmt = select(FilingJob).where(
        (FilingJob.status == FilingStatus.QUEUED.value)
        | (
            (FilingJob.status == FilingStatus.FAILED.value)
            & ((FilingJob.next_retry_at.is_(None)) | (FilingJob.next_retry_at <= now_utc))
        )
    )
    if job_id is not None:
        stmt = select(FilingJob).where(FilingJob.id == job_id)

    job = session.scalar(
        stmt.order_by(FilingJob.created_at.asc())
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if job is None:
        return None

    adapter = adapter_override or resolve_adapter(
        job.adapter_name, cfg_settings, config=config
    )

    try:
        # Crash recovery: check by complaint_id first so we never submit twice
        existing_ref = adapter.find_existing_reference(job.complaint_id)
        if existing_ref:
            job.status = FilingStatus.FILED.value
            job.external_reference = existing_ref
            job.portal_status = "SUBMITTED"
            job.last_error = None
            job.next_retry_at = None
            job.updated_at = now_utc
            _sync_complaint_filing_status(session, job, FilingStatus.FILED)
            session.flush()
            return job

        context = _build_job_context(session, job)
        result = adapter.submit(context)

        if result.status == FilingStatus.FILED and result.external_reference:
            job.status = FilingStatus.FILED.value
            job.external_reference = result.external_reference
            job.portal_status = "SUBMITTED"
            job.screenshot_path = result.screenshot_path or job.screenshot_path
            job.last_error = None
            job.next_retry_at = None
            _sync_complaint_filing_status(session, job, FilingStatus.FILED)
        elif result.status == FilingStatus.NEEDS_HUMAN:
            job.status = FilingStatus.NEEDS_HUMAN.value
            job.manual_payload = result.manual_payload
            job.last_error = result.error
            job.next_retry_at = None
            _sync_complaint_filing_status(session, job, FilingStatus.NEEDS_HUMAN)
        else:
            raise PortalAutomationError(
                result.error or "Portal submission returned no reference number",
                screenshot_path=result.screenshot_path,
            )
    except Exception as exc:  # noqa: BLE001
        job.attempt_count += 1
        job.last_error = str(exc)[:1000]
        if isinstance(exc, PortalAutomationError) and exc.screenshot_path:
            job.screenshot_path = exc.screenshot_path

        if job.attempt_count >= config.bridge_max_attempts:
            job.status = FilingStatus.NEEDS_HUMAN.value
            job.next_retry_at = None
            _sync_complaint_filing_status(session, job, FilingStatus.NEEDS_HUMAN)
        else:
            backoff_idx = min(
                job.attempt_count - 1, len(config.bridge_retry_backoff_seconds) - 1
            )
            delay_s = config.bridge_retry_backoff_seconds[backoff_idx]
            job.status = FilingStatus.FAILED.value
            job.next_retry_at = now_utc + timedelta(seconds=delay_s)
            _sync_complaint_filing_status(session, job, FilingStatus.FAILED)

    job.updated_at = now_utc
    session.flush()
    return job


@dataclass(frozen=True)
class StatusSyncResult:
    """Summary from running the portal status synchronization sweep."""

    checked_count: int
    moved_to_verification_count: int


def run_status_sync_sweep(
    session: Session,
    *,
    adapter_override: PortalAdapter | None = None,
    clock: Callable[[], datetime] = default_utc_clock,
    settings: Settings | None = None,
    config: DomainRulesConfig = DEFAULT_RULES_CONFIG,
) -> StatusSyncResult:
    """Sync FILED jobs with portal status; portal 'RESOLVED' moves ONLY to pending verification."""
    cfg_settings = settings or get_settings()
    now_utc = ensure_utc(clock())

    filed_jobs = session.scalars(
        select(FilingJob).where(
            FilingJob.status == FilingStatus.FILED.value,
            FilingJob.external_reference.is_not(None),
        )
    ).all()

    checked = 0
    moved_to_verify = 0

    for job in filed_jobs:
        if not job.external_reference:
            continue
        adapter = adapter_override or resolve_adapter(
            job.adapter_name, cfg_settings, config=config
        )
        status_res = adapter.fetch_status(job.external_reference, job.complaint_id)
        if status_res is None:
            continue

        checked += 1
        job.portal_status = status_res.portal_status
        job.last_synced_at = now_utc
        job.updated_at = now_utc

        if status_res.portal_status == "RESOLVED":
            incident = session.get(Incident, job.incident_id)
            if incident is None:
                continue
            current_wf = WorkflowStatus(incident.status)
            if current_wf == WorkflowStatus.SUBMITTED:
                apply_incident_transition(
                    session,
                    incident=incident,
                    target_status=WorkflowStatus.ASSIGNED,
                    reason=f"Portal sync ({job.external_reference}) reported progress",
                    clock=lambda n=now_utc: n,
                )
                current_wf = WorkflowStatus.ASSIGNED
            if current_wf in {WorkflowStatus.ASSIGNED, WorkflowStatus.REOPENED}:
                apply_incident_transition(
                    session,
                    incident=incident,
                    target_status=WorkflowStatus.RESOLVED_PENDING_VERIFICATION,
                    reason=(
                        f"Portal sync ({job.external_reference}) reported Resolved; "
                        "awaiting citizen verification"
                    ),
                    clock=lambda n=now_utc: n,
                )
                incident.version += 1
                moved_to_verify += 1

    session.flush()
    return StatusSyncResult(
        checked_count=checked, moved_to_verification_count=moved_to_verify
    )


def main() -> None:
    """CLI entrypoint: process all due filing jobs and sync statuses."""
    engine = get_engine()
    if engine is None:
        raise SystemExit("DATABASE_URL is not configured")

    processed = 0
    while True:
        with Session(engine) as session:
            with session.begin():
                job = process_next_filing_job(session)
                if job is None:
                    break
                processed += 1

    with Session(engine) as session:
        with session.begin():
            sync_res = run_status_sync_sweep(session)

    print(
        f"Bridge worker complete: processed={processed}, "
        f"synced={sync_res.checked_count}, "
        f"pending_verification={sync_res.moved_to_verification_count}"
    )


if __name__ == "__main__":
    main()
