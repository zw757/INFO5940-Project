# Build Instructions

ClosetCast is one Python package (`src/closetcast`) that holds all four units: U1 Foundation & Agent Core, U2 Closet, Profile & Gaps, U3 Daily, Occasion & Refine, and U4 Trip, Packing & Trip Refinement. There is no compile step. "Building" means installing the locked dependencies, checking the code and starting the app.

## Prerequisites

| Item | Value |
|---|---|
| Python | 3.12 |
| Package and project tool | [uv](https://docs.astral.sh/uv/) (CI pins 0.9.30; 0.11.x also works) |
| Dependencies | Pinned with hashes in the committed `uv.lock`, 96 packages. No unused dependencies (NFR-S.7) |
| Front-end libraries | HTMX and Pico CSS, vendored in `src/closetcast/web/static/vendor/` with checksums in `VENDORED.md`. No CDN (NFR-S.3) |
| External services | OpenAI (AI features), Open-Meteo (weather and geocoding), Nominatim (places). The app starts without an OpenAI key; AI buttons are then disabled with a banner |
| System | macOS, Linux, Windows or GitHub Codespaces. About 500 MB of disk for the virtual environment. Full-disk encryption on laptops (NFR-S.1) |

### Environment variables (`.env`, gitignored; copy from `.env.example`)

| Name | Required | Purpose |
|---|---|---|
| `OPENAI_API_KEY` | For AI features | Read only from `.env` (NFR-S.9). Never commit it or paste it into chat |
| `OPENAI_MODEL_FAST` / `OPENAI_MODEL_AGENT` | No | Defaults `gpt-6-luna` (tagging, parsing) and `gpt-6.2-sol` (plans, refinement) |
| `TRUSTED_ORIGIN` | Codespaces only | The codespace's forwarded HTTPS address for port 8000; one origin, no wildcards (NFR-S.5) |
| `OPENAI_BASE_URL` | No | Empty for OpenAI; only a local address (for example Ollama) is allowed otherwise, and the key is never sent there |
| `PORT`, `DATA_DIR`, job concurrency, timeouts | No | Defaults in `config.py`; see comments in `.env.example` |
| `DEBUG` | No | Off by default; turns on `/docs` (NFR-S.6) |
| `TZ` (shell, not `.env`) | Codespaces | Codespaces runs in UTC. Start the app with `TZ=America/New_York` so "today" and trip dates are local (interim; see the timezone proposal) |

## Build Steps

### 1. Install dependencies

```bash
pip install uv            # if uv is not installed yet
uv sync --locked
```

`--locked` fails if `uv.lock` doesn't match `pyproject.toml`, so everyone gets the same versions.

### 2. Configure the environment

```bash
cp .env.example .env
```

Then edit `.env`: add your own OpenAI key and, in Codespaces, `TRUSTED_ORIGIN`.

### 3. Check all units (the CI quality gate, run locally)

```bash
uv run ruff check src tests
uv run ruff format --check src tests
uv run mypy --strict src tests
HYPOTHESIS_PROFILE=ci uv run pytest --cov --cov-report=term
uv run coverage report --include="src/closetcast/domain/*" --fail-under=80
uv run coverage report --include="src/closetcast/tools/*" --fail-under=80
```

The same steps run in GitHub Actions (`.github/workflows/ci.yml`, job `quality-gate`) on every pull request and every push to `main`, together with the dependency audit (see `security-test-instructions.md`).

### 4. Start the app

```bash
uv run closetcast                              # laptop
TZ=America/New_York uv run closetcast          # Codespaces
```

The server binds to `127.0.0.1:8000` only (NFR-S.5). In Codespaces, open port 8000 from the **Ports** tab and keep it **Private**.

### 5. Verify the build

- **Expected startup log** (JSON lines): `starting` with `llm_configured: true` and the two model names, a `closet cleanup` line, then `ready` and `Application startup complete`.
- **Health check**: `GET http://127.0.0.1:8000/health` returns status and configuration fields, no key.
- **Artifacts**: no build output. Runtime data goes to the gitignored `data/` folder: the SQLite database, uploaded photos and rotating JSON logs in `data/logs/` (NFR-S.2).
- **Acceptable warnings**: uv may warn that `UV_NATIVE_TLS` is deprecated if that variable is set; use `UV_SYSTEM_CERTS=1` instead.

## Troubleshooting

### `uv sync --locked` fails
- **Cause**: `pyproject.toml` was changed without updating the lock, or a proxy blocks the package index.
- **Solution**: run `uv lock` on a branch, commit `uv.lock`, then `uv sync --locked`. Behind a TLS-inspecting proxy, set `UV_SYSTEM_CERTS=1`.

### mypy or ruff fails
- **Cause**: new code without type hints, or formatting drift.
- **Solution**: `uv run ruff format src tests`, `uv run ruff check --fix src tests`, then fix the remaining mypy messages by hand.

### `address already in use` on port 8000
- **Cause**: an earlier ClosetCast server is still running.
- **Solution**: press Ctrl+C in that terminal, or `pkill -f closetcast`, then start again.

### 403 `ORIGIN_NOT_ALLOWED` in Codespaces
- **Cause**: `TRUSTED_ORIGIN` is missing or doesn't match the forwarded address.
- **Solution**: copy the HTTPS address for port 8000 from the Ports tab into `TRUSTED_ORIGIN` and restart.

### AI buttons disabled ("AI not configured")
- **Cause**: `OPENAI_API_KEY` is empty, or the account has no credit (`LLM_QUOTA_EXHAUSTED`).
- **Solution**: add a key to `.env` or add credit, then restart.
