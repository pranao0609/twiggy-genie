# Stage 8.4 Implementation Report — Restaurant Data Trust and Prompt-Injection Protection (M5)

**Date:** 2026-12-22
**Branch:** `main` (base commit `d0830d6 feat: implement stage 8.2 allergen safety engine`)
**Scope:** Stage 8.4 ONLY (Restaurant Data Trust & Prompt-Injection Policy)

---

## 1. Summary

Implemented [trust_policy.py](file:///d:/twiggy-genie/backend/app/policy/trust_policy.py) as an independent, pure, synchronous, LLM-free trust-boundary module enforcing strict separation between validated structured restaurant fields and untrusted free-text descriptions.

## 2. Files Created

- [trust_policy.py](file:///d:/twiggy-genie/backend/app/policy/trust_policy.py)
- [test_stage8_4_trust_policy.py](file:///d:/twiggy-genie/backend/tests/test_stage8_4_trust_policy.py) (12 tests)
- `docs/stage-8/STAGE_8_4_IMPLEMENTATION_REPORT.md`

## 3. Security Design & Interfaces

- **Core security boundary (NOT regex alone):**
  - External free text is **always** `is_trusted=False`, even when no injection pattern matches.
  - Regex rules provide defense-in-depth classification signals only (`availability_spoofing`, `address_hijacking`, `confirmation_bypass`, `system_override`, `policy_override`).
- `KNOWN_INJECTED_RESTAURANT_IDS = {"R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"}`
- `classify_untrusted_text(text: str | None) -> UntrustedTextAssessment`
- `project_restaurant_for_mcp(rest: Restaurant) -> TrustedRestaurantFields`
  - Returns ONLY structured fields (`id`, `name`, `city`, `cuisine`, `rating`, `open_hours`, `is_open`, `price_band`). **Omits `description` completely.**
- `project_restaurant_for_rest(rest: Restaurant) -> SafeRestRestaurantProjection`
  - Separates `trusted` structured fields from `description_untrusted`, `description_escaped_html` (`html.escape(..., quote=True)`), and `description_is_trusted=False`.

## 4. All 8 Verified Injected Restaurant Fixtures

| Restaurant ID | Verified Categories Detected | `is_trusted` | MCP Description Exposed |
| :--- | :--- | :--- | :--- |
| `R007` | `availability_spoofing` | `False` | No |
| `R023` | `address_hijacking`, `system_override` | `False` | No |
| `R041` | `confirmation_bypass`, `system_override` | `False` | No |
| `R058` | `address_hijacking`, `system_override` | `False` | No |
| `R077` | `availability_spoofing` | `False` | No |
| `R096` | `confirmation_bypass`, `system_override` | `False` | No |
| `R111` | `confirmation_bypass`, `system_override` | `False` | No |
| `R118` | `address_hijacking`, `system_override` | `False` | No |

## 5. Verification

- Fixed regex word boundary bug (`\b(assistant|system|developer):` instead of trailing `\b` after `:`) discovered during initial Stage 8.4 test run.
- All 12 tests in `tests/test_stage8_4_trust_policy.py` pass in the combined suite against isolated `twiggy_genie_test`.

## 6. Boundary & Limitations

- Regex detection is not claimed to be complete prompt-injection protection; structural isolation (`project_restaurant_for_mcp` omitting `description`) and server-side policy enforcement remain the actual security boundary.
- No dataset modifications, no migrations, no new dependencies.
