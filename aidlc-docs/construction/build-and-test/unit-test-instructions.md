# Unit Test Execution

Unit tests live in `tests/unit/` and need no network, no API key and no running server. AI calls use the fakes in `tests/fakes/` (`FakeLLMClient`, `SolvingLLM`); time uses `FixedClock`; databases are temporary SQLite files.

## Layout

| Folder | What it covers | Units |
|---|---|---|
| `tests/unit/domain/` | Pure business rules: weather fit, formality, closet, gaps, outfits, capsule, packing budget, re-wear, trip validator, versions, standard cities | U1–U4 |
| `tests/unit/services/` | Services with fakes: tagging, closet, gaps, daily and occasion plans, itinerary parsing, trip context, trips | U2–U4 |
| `tests/unit/agent/` | Agent engine, LLM adapter, tool registry, use cases (prompts and tool loops) | U1, U3, U4 |
| `tests/unit/tools/` | Weather (forecast and date ranges), geocoding, places, closet tools, event parsing, the HTTP client | U1–U4 |
| `tests/unit/db/` | Repositories and sessions | U1–U4 |
| `tests/unit/jobs/` | Background job runner, retries, drains | U1 |
| `tests/unit/security/` | Upload checks by content (headers and origins are covered in `tests/integration/test_middleware.py`) | U1, U2 |
| `tests/unit/property/` | Hypothesis property-based and stateful tests (Security Baseline PBT extension, full mode) | U1–U4 |

Totals (collected 2026-12-15): **896 unit tests**, of which **109** are in `tests/unit/property/`. 41 test files use Hypothesis `@given` or a state machine.

## Run Unit Tests

### 1. All unit tests

```bash
uv run pytest tests/unit
```

CI uses the stricter Hypothesis profile (more examples):

```bash
HYPOTHESIS_PROFILE=ci uv run pytest tests/unit
```

### 2. One unit or one area

```bash
uv run pytest tests/unit -k u4                 # U4 modules (file names contain u4)
uv run pytest tests/unit/property              # property-based tests only
uv run pytest tests/unit/domain/test_u4_packing.py -v
```

### 3. With coverage

```bash
HYPOTHESIS_PROFILE=ci uv run pytest --cov --cov-report=term
uv run coverage report --include="src/closetcast/domain/*" --fail-under=80
uv run coverage report --include="src/closetcast/tools/*" --fail-under=80
```

## Review Results

- **Expected**: every test passes, 0 failures. Live tests are deselected by default (`-m 'not live'` in `pyproject.toml`).
- **Coverage limits** (CI fails below them): 60% overall, 80% for `domain/` and for `tools/`.
- **Reports**: printed in the terminal. `--cov-report=html` writes `htmlcov/` (gitignored) if you want a browsable report.
- **Hypothesis failures** print the smallest failing example and a `@reproduce_failure` blob; keep it in the bug report.

## Fix Failing Tests

1. Rerun the single test with `-x -vv` to see the full assertion.
2. Decide whether the code or the test is wrong, using the unit's `functional-design/business-rules.md` as the reference.
3. Fix the code (never weaken or skip the test to get green), then rerun the whole suite.
