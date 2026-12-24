"""Dataset loader and validator for the 40 official Twiggy Genie sample intents."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.evaluation.models import IntentFixture, IntentProfile

DEFAULT_INTENTS_PATH = (
    Path(__file__).resolve().parent.parent.parent
    / "data"
    / "extracted"
    / "twiggy_genie_v1"
    / "intents.json"
)


def load_intent_fixtures(path: Path | None = None) -> tuple[list[IntentFixture], dict[str, Any]]:
    """Load and validate sample intents without modifying or discarding any source fixture.

    Returns (fixtures, metadata) including duplicate-text and schema-warning diagnostics.
    """
    target = path or DEFAULT_INTENTS_PATH
    if not target.exists():
        raise FileNotFoundError(f"Intent dataset file not found: {target}")

    raw_data = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(raw_data, list):
        raise ValueError("intents.json must contain a JSON array.")

    fixtures: list[IntentFixture] = []
    seen_ids: set[int] = set()
    seen_texts: dict[str, list[int]] = {}
    malformed: list[str] = []

    for idx, entry in enumerate(raw_data):
        if not isinstance(entry, dict):
            malformed.append(f"index {idx}: expected object")
            continue
        raw_id = entry.get("id")
        raw_text = entry.get("text")
        raw_profile = entry.get("profile")
        raw_expect = entry.get("expect")
        if not isinstance(raw_id, int) or not isinstance(raw_text, str) or not raw_text.strip():
            malformed.append(f"index {idx}: missing valid id or text")
            continue
        if raw_id in seen_ids:
            malformed.append(f"duplicate intent id: {raw_id}")
            continue
        if not isinstance(raw_profile, dict):
            malformed.append(f"id {raw_id}: missing valid profile object")
            continue

        seen_ids.add(raw_id)
        norm_text = " ".join(raw_text.strip().lower().split())
        seen_texts.setdefault(norm_text, []).append(raw_id)

        profile = IntentProfile.model_validate(raw_profile)
        expect = raw_expect if isinstance(raw_expect, dict) else {}
        fixtures.append(
            IntentFixture(
                scenario_id=f"INT-{raw_id:03d}",
                source_id=raw_id,
                profile=profile,
                text=raw_text.strip(),
                expect=expect,
            )
        )

    duplicate_text_groups = {
        txt: ids for txt, ids in seen_texts.items() if len(ids) > 1
    }
    metadata = {
        "path": str(target),
        "raw_count": len(raw_data),
        "loaded_count": len(fixtures),
        "unique_text_count": len(seen_texts),
        "duplicate_text_group_count": len(duplicate_text_groups),
        "malformed_entries": malformed,
    }
    return fixtures, metadata
