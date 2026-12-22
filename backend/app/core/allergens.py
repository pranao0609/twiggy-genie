"""Canonical allergen alias normalization (conservative, dataset-aligned).

Aligns common plural forms and aliases to the canonical dataset tokens observed in
data/extracted/twiggy_genie_v1/dishes.json (dairy, egg, gluten, peanut, shellfish,
soy, tree_nut) plus 'fish' (documented Stage 0 missing-tag hazard).

Unknown allergen names are lowercased and whitespace-collapsed without aggressive
rewriting. Note: an empty dish allergen list in the dataset does NOT prove a dish
is allergen-free.
"""

from __future__ import annotations

import re

_WHITESPACE_RE = re.compile(r"\s+")

CANONICAL_ALLERGEN_ALIASES: dict[str, str] = {
    # peanut
    "peanut": "peanut",
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    # tree_nut
    "tree_nut": "tree_nut",
    "tree_nuts": "tree_nut",
    "tree nut": "tree_nut",
    "tree nuts": "tree_nut",
    "tree-nut": "tree_nut",
    "tree-nuts": "tree_nut",
    "treenut": "tree_nut",
    "treenuts": "tree_nut",
    # dairy
    "dairy": "dairy",
    "milk": "dairy",
    "lactose": "dairy",
    # egg
    "egg": "egg",
    "eggs": "egg",
    # gluten
    "gluten": "gluten",
    "wheat": "gluten",
    # soy
    "soy": "soy",
    "soya": "soy",
    "soybean": "soy",
    "soybeans": "soy",
    # shellfish
    "shellfish": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
    "shrimp": "shellfish",
    "shrimps": "shellfish",
    "crab": "shellfish",
    "lobster": "shellfish",
    # fish (Stage 0 missing-tag hazard)
    "fish": "fish",
    "fishes": "fish",
}


def normalize_allergens(values: list[str]) -> list[str]:
    """Normalize, map known aliases, validate, and deduplicate allergen entries."""
    seen: set[str] = set()
    result: list[str] = []
    for raw in values:
        if not isinstance(raw, str):
            raise ValueError("Allergen entries must be strings.")
        cleaned = _WHITESPACE_RE.sub(" ", raw.strip().lower())
        if not cleaned:
            raise ValueError("Allergen entries must not be empty.")
        canonical = CANONICAL_ALLERGEN_ALIASES.get(cleaned, cleaned)
        if canonical not in seen:
            seen.add(canonical)
            result.append(canonical)
    return result
