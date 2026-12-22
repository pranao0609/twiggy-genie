# Security Summary — Twiggy Genie

Full threat register (`T-01`–`T-11`) and independent prompt-injection regression tests (`PI-R007`–`PI-R118`): [docs/stage-1/THREAT_MODEL.md](stage-1/THREAT_MODEL.md).

## Implemented in Stage 2
- **Password Hashing:** Argon2id (`argon2-cffi`); eval accounts receive unusable random hashes.
- **JWT Auth:** Signed HS256 JWTs requiring `sub`, `exp`, `iat`, and `>= 32`-character `JWT_SECRET_KEY`. Caller-supplied `user_id` is never trusted.
- **Ownership Enforcement:** User-scoped queries on profile/addresses plus PostgreSQL composite FK `(default_address_id, user_id) → addresses(id, user_id)`.
- **Multi-Worker Safe Rate Limiting:** PostgreSQL fixed-window atomic counters (`rate_limit_buckets`) on `POST /api/auth/signup`, `POST /api/auth/login`, and `POST /api/eval/token`, plus `MAX_EVAL_USERS` capacity cap.
- **Secret Redaction:** Structured JSON logger redacts `password`, `token`, `secret`, `authorization`, `api_key`, `confirmation_id`, and `Bearer ...` headers.
- **Test DB Isolation:** `tests/conftest.py` strictly validates `TEST_DATABASE_URL` and refuses `twiggy_genie`, `prod*`, or `DATABASE_URL` collisions.
- **CORS:** Explicit allow-list from `ALLOWED_ORIGINS` (never wildcard `*` with credentials).

## Enforced by Design for Stages 3–5
- **Prompt-Injection Exclusion:** Restaurant `description` (8 injected records: `R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`) is excluded from model-facing MCP outputs and rendered strictly as escaped plain text on UI-only REST endpoints.
- **Conservative Allergen Safety:** Empty `allergens: []` never proves allergen-free; fish-named dishes hard-blocked for `fish`-allergic users; uncertain `Bhel Puri`/gluten items never auto-added.
- **Distinct Confirmation & High-Value Approval:** Single-use SHA-256 hashed CSPRNG tokens for both `confirmation_id` and `high_value_approval_token` (`> ₹2,000`, non-MCP endpoint only).
- **XSS & Memory Poisoning Prevention:** React auto-escaping (no `dangerouslySetInnerHTML`) and allow-listed structured `user_preferences`.
