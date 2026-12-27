"""Tests for Gemini AI triage with faked client and fallback rules."""

import json

from app.config import Settings
from app.domain.enums import Category
from app.services.ai_triage import triage_complaint_text


class _FakeGeminiClient:
    def __init__(self, payload_or_exc: str | Exception) -> None:
        self._payload_or_exc = payload_or_exc
        self.calls: list[dict[str, object]] = []

    def generate_triage_json(self, *, model: str, text: str, timeout_ms: int) -> str:
        self.calls.append({"model": model, "text": text, "timeout_ms": timeout_ms})
        if isinstance(self._payload_or_exc, Exception):
            raise self._payload_or_exc
        return self._payload_or_exc


def test_ai_triage_uses_configured_model_and_validates_json() -> None:
    """Gemini output is validated by Pydantic and uses GEMINI_MODEL from settings."""
    settings = Settings(gemini_api_key="fake-key", gemini_model="gemini-2.5-pro")
    fake = _FakeGeminiClient(
        json.dumps(
            {
                "category": "water_sewage",
                "hazard": True,
                "summary_en": "Open sewage overflow reported in Devanagari.",
                "confidence": 0.92,
            }
        )
    )

    res = triage_complaint_text(
        complaint_text="सड़क पर सीवर ओवरफ्लो हो रहा है 🚧",
        user_category=Category.OTHER,
        settings=settings,
        client=fake,
    )

    assert res.used_ai is True
    assert res.category == Category.WATER_SEWAGE
    assert res.hazard is True
    assert res.summary_en == "Open sewage overflow reported in Devanagari."
    assert res.confidence == 0.92
    assert fake.calls[0]["model"] == "gemini-2.5-pro"


def test_ai_triage_falls_back_on_timeout_quota_bad_json_or_low_confidence() -> None:
    """Timeouts, quota errors, bad JSON, and low confidence fall back safely."""
    settings = Settings(gemini_api_key="fake-key", gemini_model="gemini-2.5-flash")

    for failure in (
        TimeoutError("Gemini timed out"),
        RuntimeError("429 Resource Exhausted"),
        "not-valid-json{{{",
        json.dumps(
            {
                "category": "garbage",
                "hazard": False,
                "summary_en": "Uncertain.",
                "confidence": 0.35,
            }
        ),
    ):
        res = triage_complaint_text(
            complaint_text="Nali mein open manhole hai please fix immediately",
            user_category=Category.WATER_SEWAGE,
            settings=settings,
            client=_FakeGeminiClient(failure),
        )
        assert res.used_ai is False
        assert res.category == Category.WATER_SEWAGE
        assert res.hazard is True
        assert res.summary_en is None


def test_ai_triage_skips_ai_for_empty_photo_only_text() -> None:
    """Empty text (photo-only complaint) never fails and uses user's category."""
    settings = Settings(gemini_api_key="fake-key")
    fake = _FakeGeminiClient("{}")

    res = triage_complaint_text(
        complaint_text="   ",
        user_category=Category.POTHOLE,
        settings=settings,
        client=fake,
    )

    assert res.used_ai is False
    assert res.category == Category.POTHOLE
    assert res.fallback_reason == "empty_text"
    assert fake.calls == []
