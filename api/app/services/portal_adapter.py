"""PortalAdapter interface, Playwright MockPortalAdapter, and ManualAssistedAdapter."""

import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from playwright.sync_api import sync_playwright

from app.domain.enums import FilingStatus


class PortalAutomationError(RuntimeError):
    """Raised when automated portal submission or selector lookup fails."""

    def __init__(self, message: str, *, screenshot_path: str | None = None) -> None:
        super().__init__(message)
        self.screenshot_path = screenshot_path


@dataclass(frozen=True)
class PortalJobContext:
    """Data passed to a portal adapter for filing a complaint."""

    job_id: uuid.UUID
    complaint_id: uuid.UUID
    incident_id: uuid.UUID
    category: str
    ward_name: str
    description: str
    lat: float
    lng: float


@dataclass(frozen=True)
class PortalSubmitResult:
    """Outcome from PortalAdapter.submit."""

    status: FilingStatus
    external_reference: str | None = None
    screenshot_path: str | None = None
    manual_payload: dict[str, object] | None = None
    error: str | None = None


@dataclass(frozen=True)
class PortalStatusResult:
    """Outcome from PortalAdapter.fetch_status."""

    portal_status: str  # SUBMITTED | IN_PROGRESS | RESOLVED | UNKNOWN
    raw_label: str


class PortalAdapter(Protocol):
    """Pluggable portal filing and status synchronization adapter."""

    adapter_name: str

    def find_existing_reference(self, complaint_id: uuid.UUID) -> str | None:
        """Check whether this complaint_id was already submitted before a crash."""
        ...

    def submit(self, context: PortalJobContext) -> PortalSubmitResult:
        """File the complaint on the target portal or produce manual instructions."""
        ...

    def fetch_status(
        self, external_reference: str, complaint_id: uuid.UUID
    ) -> PortalStatusResult | None:
        """Fetch current status from the portal, or None if manual-only."""
        ...


class ManualAssistedAdapter:
    """Safe default adapter for real portals: never automates or scrapes external sites."""

    adapter_name = "manual_assisted"

    def find_existing_reference(self, complaint_id: uuid.UUID) -> str | None:
        return None

    def submit(self, context: PortalJobContext) -> PortalSubmitResult:
        copy_text = (
            f"Complaint ID: {context.complaint_id}\n"
            f"Category: {context.category}\n"
            f"Ward: {context.ward_name}\n"
            f"Location: {context.lat:.6f}, {context.lng:.6f}\n"
            f"Details: {context.description or 'Photo evidence attached'}"
        )
        return PortalSubmitResult(
            status=FilingStatus.NEEDS_HUMAN,
            manual_payload={
                "copy_text": copy_text,
                "complaint_id": str(context.complaint_id),
                "category": context.category,
                "ward_name": context.ward_name,
                "coordinates": f"{context.lat:.6f}, {context.lng:.6f}",
            },
        )

    def fetch_status(
        self, external_reference: str, complaint_id: uuid.UUID
    ) -> PortalStatusResult | None:
        return None


class MockPortalAdapter:
    """Playwright automation adapter targeting ONLY our fictional /mock-portal (DEMO_MODE)."""

    adapter_name = "mock_portal"

    def __init__(
        self,
        *,
        base_url: str,
        screenshot_dir: Path,
        demo_mode: bool,
        timeout_ms: int = 10000,
    ) -> None:
        if not demo_mode:
            raise RuntimeError("MockPortalAdapter is disabled unless DEMO_MODE=true")
        self._base_url = base_url.rstrip("/")
        self._screenshot_dir = screenshot_dir
        self._screenshot_dir.mkdir(parents=True, exist_ok=True)
        self._timeout_ms = timeout_ms

    def _portal_url(self) -> str:
        return f"{self._base_url}/mock-portal"

    def find_existing_reference(self, complaint_id: uuid.UUID) -> str | None:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            page.set_default_timeout(self._timeout_ms)
            try:
                page.goto(self._portal_url(), wait_until="networkidle")
                search_input = page.locator("#mock-status-search")
                if search_input.count() == 0:
                    return None
                search_input.fill(str(complaint_id))
                page.locator("#mock-status-search-btn").click()
                ref_loc = page.locator("#mock-status-ref")
                ref_loc.wait_for(state="visible", timeout=3000)
                found_ref = ref_loc.inner_text().strip()
                if found_ref.startswith("DEMO-"):
                    return found_ref
                return None
            except Exception:
                return None
            finally:
                browser.close()

    def submit(self, context: PortalJobContext) -> PortalSubmitResult:
        existing_ref = self.find_existing_reference(context.complaint_id)
        if existing_ref:
            return PortalSubmitResult(
                status=FilingStatus.FILED,
                external_reference=existing_ref,
            )

        shot_name = f"job-{context.job_id}-{uuid.uuid4().hex[:8]}.png"
        shot_path = self._screenshot_dir / shot_name

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            page.set_default_timeout(self._timeout_ms)
            try:
                page.goto(self._portal_url(), wait_until="networkidle")
                page.locator("#mock-complaint-id").wait_for(state="visible")
                page.locator("#mock-complaint-id").fill(str(context.complaint_id))
                page.locator("#mock-category").select_option(context.category)
                page.locator("#mock-ward").fill(context.ward_name)
                page.locator("#mock-location").fill(
                    f"{context.lat:.6f}, {context.lng:.6f}"
                )
                page.locator("#mock-description").fill(
                    context.description or "Photo evidence attached"
                )
                page.locator("#mock-submit-btn").click()

                ref_el = page.locator("#mock-ref-output")
                ref_el.wait_for(state="visible")
                ref_text = ref_el.inner_text().strip()
                if not ref_text.startswith("DEMO-"):
                    raise PortalAutomationError(
                        f"Unexpected mock portal reference: {ref_text!r}"
                    )

                page.screenshot(path=str(shot_path), full_page=True)
                return PortalSubmitResult(
                    status=FilingStatus.FILED,
                    external_reference=ref_text,
                    screenshot_path=shot_name,
                )
            except Exception as exc:
                fail_name = f"fail-{context.job_id}-{uuid.uuid4().hex[:8]}.png"
                fail_path = self._screenshot_dir / fail_name
                saved_fail: str | None = None
                try:
                    self._screenshot_dir.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(fail_path), full_page=False, timeout=5000)
                    saved_fail = fail_name
                except Exception as shot_exc:
                    saved_fail = None
                    raise PortalAutomationError(
                        f"MockPortalAdapter failed: {exc} (screenshot error: {shot_exc})",
                        screenshot_path=None,
                    ) from exc
                raise PortalAutomationError(
                    f"MockPortalAdapter failed: {exc}",
                    screenshot_path=saved_fail,
                ) from exc
            finally:
                browser.close()

    def fetch_status(
        self, external_reference: str, complaint_id: uuid.UUID
    ) -> PortalStatusResult | None:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            page.set_default_timeout(self._timeout_ms)
            try:
                page.goto(self._portal_url(), wait_until="networkidle")
                page.locator("#mock-status-search").fill(external_reference)
                page.locator("#mock-status-search-btn").click()
                val_el = page.locator("#mock-status-value")
                try:
                    val_el.wait_for(state="visible", timeout=3000)
                except Exception:
                    return PortalStatusResult(
                        portal_status="UNKNOWN", raw_label="NOT_FOUND"
                    )
                raw = val_el.inner_text().strip().upper()
                if raw in {"SUBMITTED", "IN_PROGRESS", "RESOLVED"}:
                    return PortalStatusResult(portal_status=raw, raw_label=raw)
                return PortalStatusResult(portal_status="UNKNOWN", raw_label=raw)
            finally:
                browser.close()
