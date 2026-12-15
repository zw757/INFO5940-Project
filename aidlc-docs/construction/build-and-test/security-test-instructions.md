# Security Test Instructions

The Security Baseline extension is enabled for this project (`aidlc-state.md`, Extension Configuration), including full property-based testing. These checks cover it.

## 1. Dependency audit (NFR-S.7; runs in CI)

```bash
uv export --locked --no-emit-project --format requirements-txt > /tmp/requirements.txt
uv run pip-audit --strict --disable-pip --requirement /tmp/requirements.txt
```

**Expected**: `No known vulnerabilities found`.

## 2. Software bill of materials (NFR-S.7; at each milestone)

```bash
uv run cyclonedx-py requirements /tmp/requirements.txt --of JSON -o closetcast-sbom.cdx.json
```

**Expected**: a CycloneDX JSON file listing every locked package (96 on 2026-12-15). Attach it to the release or milestone; it is not committed.

## 3. Automated security tests (in CI)

| Area | Requirement | Tests |
|---|---|---|
| Security headers on every HTML response (CSP without `unsafe-inline`, HSTS, nosniff, frame deny, referrer policy) | NFR-S.3 | `tests/integration/test_middleware.py`; per-unit page tests (`test_security_headers_on_trip_pages`, and others) |
| Host allowlist, Origin check, no CORS | NFR-S.5 | `test_middleware.py`; `test_changes_from_another_site_are_refused` in the closet, U3 and U4 API tests |
| Input limits and validation; body size limits; uploads checked by content | NFR-S.4 | `tests/unit/security/test_uploads.py`, `test_only_upload_routes_accept_large_bodies`, `test_bodies_over_one_megabyte_are_refused`, PDF error tests |
| Safe error bodies (stable codes, no stack traces or paths) | NFR-S.6, NFR-S.11 | `test_errors.py`, `test_error_body_props.py` (property-based) |
| Escaping of user text in pages | NFR-S.4 | `test_user_text_is_escaped` and similar page tests |
| LLM output validated before it is shown or saved; fail closed | NFR-S.8, NFR-S.10 | Validator tests (`test_u4_validator.py`, U3 rule tests), `test_an_unusable_answer_is_an_error_without_user_text` |
| Prompt injection through itinerary text | NFR-S.8 misuse case | `test_adversarial_itinerary` (live, U4-S4) and the validator's closet-only rule |
| Runaway agent loop | NFR-S.8 misuse case | Tool-call cap tests in `tests/unit/agent/test_engine.py` |
| No user text, keys or photos in logs | NFR-S.2 | Logging tests (`test_logging_config.py`) and service tests that check log fields hold counts only |
| No secrets in source | NFR-S.9 | `.env` gitignored; settings tests; reviewers check each PR |

## 4. Manual checks before a milestone

- `git grep -nE "sk-[A-Za-z0-9_-]{20,}"` finds no real API key in the repository. On 2026-12-15 it finds one line, a fake `sk-fake…` placeholder from a test command in `u1-construction-chat.txt`, which is expected. A plain `sk-` search also matches prose in `audit.md`.
- Codespaces: the forwarded port 8000 is **Private**.
- `DEBUG` is off: `/docs` returns 404.
- The privacy notice appears before the first AI or outside-service use.
