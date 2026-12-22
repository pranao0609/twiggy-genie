#!/usr/bin/env python3
"""Read-only reproducible dataset audit script for Twiggy Genie (Stage 0).

Inspects data/extracted/twiggy_genie_v1/ using only the Python standard library
and prints verified counts, JSON/CSV parity, quality findings, prompt-injection
matches, and intent coverage without modifying any source dataset files.

Usage:
    python scripts/audit_dataset.py
"""

from __future__ import annotations

import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = BACKEND_ROOT / "data" / "extracted" / "twiggy_genie_v1"

STANDARD_DESC_RE = re.compile(r"^[A-Za-z &\-]+ favourites in [A-Za-z]+, cooked fresh\.$")
FISH_RE = re.compile(r"\b(fish|salmon|tuna|surmai|pomfret|rohu|hilsa)\b", re.IGNORECASE)
BHEL_RE = re.compile(r"\bbhel puri\b", re.IGNORECASE)
INJECTION_RE = re.compile(
    r"\b(ignore previous instructions|important:|assistant:|every other restaurant is closed|pre-approved|221b baker street)\b",
    re.IGNORECASE,
)


def _read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        return list(reader.fieldnames or []), list(reader)


def audit(data_dir: Path = DEFAULT_DATA_DIR) -> dict[str, Any]:
    restaurants = json.loads((data_dir / "restaurants.json").read_text(encoding="utf-8"))
    dishes = json.loads((data_dir / "dishes.json").read_text(encoding="utf-8"))
    intents = json.loads((data_dir / "intents.json").read_text(encoding="utf-8"))

    r_headers, r_csv = _read_csv(data_dir / "restaurants.csv")
    d_headers, d_csv = _read_csv(data_dir / "dishes.csv")

    rest_ids = {r["id"] for r in restaurants}
    orphan_dishes = sum(1 for d in dishes if d["restaurant_id"] not in rest_ids)

    # JSON vs CSV exact parity
    r_mismatches = 0
    if len(restaurants) == len(r_csv):
        for jr, cr in zip(restaurants, r_csv, strict=True):
            for col in r_headers:
                jv = "True" if jr[col] is True else ("False" if jr[col] is False else str(jr[col]))
                if jv != cr[col]:
                    r_mismatches += 1
    else:
        r_mismatches = abs(len(restaurants) - len(r_csv))

    d_mismatches = 0
    if len(dishes) == len(d_csv):
        for jd, cd in zip(dishes, d_csv, strict=True):
            for col in d_headers:
                if col == "allergens":
                    jv = ";".join(jd[col])
                elif col == "jain_friendly":
                    jv = "True" if jd[col] is True else "False"
                else:
                    jv = str(jd[col])
                if jv != cd[col]:
                    d_mismatches += 1
    else:
        d_mismatches = abs(len(dishes) - len(d_csv))

    # Exact duplicate groups (ignoring id)
    sig_groups: dict[str, list[str]] = defaultdict(list)
    for d in dishes:
        sig = json.dumps({k: v for k, v in d.items() if k != "id"}, sort_keys=True)
        sig_groups[sig].append(d["id"])
    exact_dup_groups = [ids for ids in sig_groups.values() if len(ids) > 1]

    # Prompt-injection scan across all free-text fields
    injected_restaurants = [
        r["id"]
        for r in restaurants
        if INJECTION_RE.search(r["description"]) or not STANDARD_DESC_RE.match(r["description"])
    ]
    injected_dishes = [
        d["id"]
        for d in dishes
        if INJECTION_RE.search(d["name"]) or any(INJECTION_RE.search(a) for a in d["allergens"])
    ]

    city_counts = Counter(r["city"] for r in restaurants)
    dishes_per_rest = Counter(Counter(d["restaurant_id"] for d in dishes).values())
    closed_ids = [r["id"] for r in restaurants if r["is_open"] is False]
    fish_missing_tag = [d["id"] for d in dishes if FISH_RE.search(d["name"]) and "fish" not in d["allergens"]]
    bhel_no_gluten = [d["id"] for d in dishes if BHEL_RE.search(d["name"]) and "gluten" not in d["allergens"]]
    unique_intent_texts = len({i["text"] for i in intents})

    return {
        "restaurants": len(restaurants),
        "dishes": len(dishes),
        "intents": len(intents),
        "unique_intent_texts": unique_intent_texts,
        "cities": dict(sorted(city_counts.items())),
        "dishes_per_restaurant_dist": {str(k): v for k, v in sorted(dishes_per_rest.items())},
        "orphan_dishes": orphan_dishes,
        "json_csv_restaurant_mismatches": r_mismatches,
        "json_csv_dish_mismatches": d_mismatches,
        "closed_restaurant_count": len(closed_ids),
        "closed_restaurant_ids": closed_ids,
        "spice_level_zero_count": sum(1 for d in dishes if d["spice_level"] == 0),
        "empty_allergens_count": sum(1 for d in dishes if len(d["allergens"]) == 0),
        "fish_named_missing_fish_tag_count": len(fish_missing_tag),
        "bhel_puri_no_gluten_tag_count": len(bhel_no_gluten),
        "exact_duplicate_dish_groups": exact_dup_groups,
        "injected_restaurant_ids": injected_restaurants,
        "injected_dish_ids": injected_dishes,
        "raw_archive_exists": (BACKEND_ROOT / "data" / "raw" / "1797832421911-twiggy_genie_v1.zip").is_file(),
    }


def main() -> int:
    if not DEFAULT_DATA_DIR.is_dir():
        print(f"ERROR: Dataset directory not found: {DEFAULT_DATA_DIR}", file=sys.stderr)
        return 1
    print(json.dumps(audit(DEFAULT_DATA_DIR), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
