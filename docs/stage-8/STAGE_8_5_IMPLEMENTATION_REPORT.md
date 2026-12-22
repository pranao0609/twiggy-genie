# Stage 8.5 Implementation Report — Centralized Authorization Policy (M5)

**Date:** 2026-12-22
**Branch:** `main` (base commit `d0830d6 feat: implement stage 8.2 allergen safety engine`)
**Scope:** Stage 8.5 ONLY (Centralized Authorization & Resource-Ownership Policy)

---

## 1. Summary

Implemented [authorization_policy.py](file:///d:/twiggy-genie/backend/app/policy/authorization_policy.py) as an independent, pure, synchronous, LLM-free ownership policy module built strictly on top of the authenticated server-side `User` identity from `app.auth.dependencies`, and reused `assert_address_owner()` in [profile_service.py](file:///d:/twiggy-genie/backend/app/services/profile_service.py).

## 2. Files Created and Modified

| Status | File | Description |
| :--- | :--- | :--- |
| Created | `backend/app/policy/authorization_policy.py` | Reusable `assert_authenticated_user_active`, `assert_resource_owner`, `assert_cart_owner`, `assert_profile_owner`, `assert_address_owner`. |
| Modified | `backend/app/services/profile_service.py` | Reuses `assert_address_owner()` when validating `default_address_id` ownership in `update_user_profile()`. |
| Created | `backend/tests/test_stage8_5_authorization_policy.py` | 3 comprehensive tests covering unit ownership checks, cross-user cart/address API isolation, client-supplied `user_id` rejection, revoked/expired/inactive/malformed JWT rejection, and anonymous catalogue compatibility. |
| Created | `docs/stage-8/STAGE_8_5_IMPLEMENTATION_REPORT.md` | This report. |

## 3. Preserved Authentication & Authorization Guarantees

- JWT HS256 validation, required `sub`/`exp`/`iat`/`jti` claims, expiration checks, PostgreSQL `revoked_tokens` lookup, and `User.is_active` enforcement remain intact in `app.auth.dependencies`.
- Optional auth on catalogue endpoints (`GET /api/restaurants`, `GET /api/restaurants/{id}`) continues allowing anonymous browsing while rejecting malformed/expired/revoked Bearer headers with `401`.
- Composite foreign-key protection for `user_profiles.default_address_id` remains untouched.
- Future Stage 9 order services can directly reuse `assert_resource_owner(order.user_id, current_user.id, resource_type="order")`.

## 4. Verification

- All 3 tests in `tests/test_stage8_5_authorization_policy.py` pass in the combined suite against isolated `twiggy_genie_test`.
- Fixed test route path from `/api/profile/addresses` to the actual `/api/addresses` endpoint.

## 5. Boundary & Limitations

- No Stage 9 order ownership endpoints implemented.
- No migrations, no new dependencies, no dataset edits.
