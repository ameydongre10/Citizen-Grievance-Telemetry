"""Demo-only seed/reset and clock-advance tooling (strictly forbidden in production)."""

import argparse
import shutil
import sys
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_engine
from app.seed import seed_all
from app.services.escalation import run_escalation_sweep
from app.services.media import resolve_writable_upload_dir


def assert_demo_only(settings: Settings | None = None) -> Settings:
    """Ensure demo tooling can never run in production or when DEMO_MODE is false."""
    cfg = settings or get_settings()
    env_norm = cfg.environment.strip().lower()
    if env_norm in {"production", "prod"}:
        raise RuntimeError("Demo controls are strictly forbidden in production")
    if not cfg.demo_mode:
        raise RuntimeError("Demo controls require DEMO_MODE=true")
    return cfg


@dataclass(frozen=True)
class DemoClockResult:
    """Outcome from shifting demo timestamps and evaluating SLA sweeps."""

    shifted_hours: float
    escalated_count: int
    auto_closed_count: int


def reset_and_seed_sample_data(
    session: Session, *, settings: Settings | None = None
) -> None:
    """Wipe transactional data and uploaded files, then re-seed SAMPLE fixtures."""
    cfg = assert_demo_only(settings)

    session.execute(
        text(
            "TRUNCATE TABLE verifications, escalation_events, status_events, "
            "filing_jobs, photos, complaints, incidents, otp_challenges, "
            "mock_portal_submissions CASCADE"
        )
    )
    session.execute(text("DELETE FROM users WHERE role = 'citizen'"))
    session.flush()

    upload_root = resolve_writable_upload_dir(cfg.upload_dir)
    if upload_root.exists():
        for child in upload_root.iterdir():
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
            else:
                child.unlink(missing_ok=True)

    seed_all(session)


def advance_demo_clock(
    session: Session,
    *,
    hours: float,
    settings: Settings | None = None,
) -> DemoClockResult:
    """Simulate time passing by shifting stored timestamps backward by `hours`."""
    assert_demo_only(settings)
    if hours <= 0 or hours > 720:
        raise ValueError("hours must be > 0 and <= 720")

    seconds = int(round(hours * 3600))

    session.execute(
        text(
            """
            UPDATE incidents
            SET created_at = created_at - make_interval(secs => :secs),
                updated_at = updated_at - make_interval(secs => :secs),
                resolved_at = CASE
                    WHEN resolved_at IS NOT NULL
                    THEN resolved_at - make_interval(secs => :secs)
                    ELSE NULL
                END,
                closed_at = CASE
                    WHEN closed_at IS NOT NULL
                    THEN closed_at - make_interval(secs => :secs)
                    ELSE NULL
                END,
                escalated_at = CASE
                    WHEN escalated_at IS NOT NULL
                    THEN escalated_at - make_interval(secs => :secs)
                    ELSE NULL
                END
            """
        ),
        {"secs": seconds},
    )
    session.execute(
        text(
            """
            UPDATE complaints
            SET created_at = created_at - make_interval(secs => :secs)
            """
        ),
        {"secs": seconds},
    )
    session.execute(
        text(
            """
            UPDATE photos
            SET created_at = created_at - make_interval(secs => :secs)
            """
        ),
        {"secs": seconds},
    )
    session.execute(
        text(
            """
            UPDATE verifications
            SET created_at = created_at - make_interval(secs => :secs)
            """
        ),
        {"secs": seconds},
    )
    session.execute(
        text(
            """
            UPDATE filing_jobs
            SET created_at = created_at - make_interval(secs => :secs),
                updated_at = updated_at - make_interval(secs => :secs)
            """
        ),
        {"secs": seconds},
    )
    session.flush()

    sweep = run_escalation_sweep(session)
    return DemoClockResult(
        shifted_hours=hours,
        escalated_count=sweep.escalated_count,
        auto_closed_count=sweep.auto_closed_count,
    )


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint: `python -m app.demo reset` or `advance-clock --hours N`."""
    parser = argparse.ArgumentParser(
        description="Demo-only SAMPLE data reset and clock control CLI"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("reset", help="Wipe transactional records and re-seed SAMPLE fixtures")
    adv = sub.add_parser("advance-clock", help="Advance demo SLA clock forward by N hours")
    adv.add_argument("--hours", type=float, required=True, help="Hours to move clock forward")

    args = parser.parse_args(argv)
    settings = get_settings()
    try:
        assert_demo_only(settings)
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    engine = get_engine()
    if engine is None:
        print("ERROR: DATABASE_URL is not configured", file=sys.stderr)
        return 1

    with Session(engine) as session:
        with session.begin():
            if args.command == "reset":
                reset_and_seed_sample_data(session, settings=settings)
                print("Reset database and re-seeded SAMPLE wards, POIs, and accounts.")
            elif args.command == "advance-clock":
                res = advance_demo_clock(session, hours=args.hours, settings=settings)
                print(
                    f"Advanced demo clock by {res.shifted_hours}h "
                    f"(escalated={res.escalated_count}, auto_closed={res.auto_closed_count})."
                )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
