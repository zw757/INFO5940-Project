# ClosetCast

**An AI stylist that plans daily outfits, event outfits and trip packing lists from the clothes you already own.**

## Team

| Full name | NetID |
| --- | --- |
| May Wu | zw757 |
| Katherine Yang | ky453 |
| Emma Dai | cd663 |

## Tools

- **AI coding agents:** Claude Code and OpenAI Codex
- **Methodology:** **AI-DLC v1.0.1**, with `CLAUDE.md` for Claude Code, `AGENTS.md` for Codex, and shared stage rules in `.aidlc-rule-details/`. [Release](https://github.com/awslabs/aidlc-workflows/releases/tag/v1.0.1)
- **LLM in the product:** The OpenAI API uses **`gpt-6-luna`** (`OPENAI_MODEL_FAST`) for photo tagging and itinerary or event parsing, and **`gpt-6.2-sol`** (`OPENAI_MODEL_AGENT`) for outfit planning and refinement. Both model names are configurable. The team switched from Google Gemini to OpenAI during Requirements Analysis on November 19.
- **Other services:** Open-Meteo (weather, geocoding), OpenStreetMap Nominatim (places)

## Problem and why an LLM fits

Getting dressed means weighing several things at once: the weather, the day's activities, the dress expectations of each place, personal style and, when traveling, luggage space. People handle this badly. Day to day, they rotate the same few outfits while most of their closet goes unworn. For trips and events, they overpack, forget the one item they needed, or misread dress codes like "cocktail attire." ClosetCast is for college students and young professionals who want quick, reliable answers to three questions: *What should I wear today? What should I wear to this event? What should I pack for this trip?* It answers using only clothes the user owns and says clearly what is missing.

An LLM fits because almost every input is unstructured and needs judgment. Clothing arrives as photos, which a vision model turns into structured attributes far faster than typing. Itineraries arrive as free text or PDFs ("Day 2: Sagrada Família, tapas, then a rooftop bar") that must be split into days, places and activities. Dress codes and cultural norms ("covered shoulders at churches") need interpretation, not lookup. Picking an outfit trades off weather, activity, formality and taste at once, and the user needs an explanation they can trust. Existing closet apps match outfits to temperature with fixed rules; they can't read an itinerary, interpret a dress code or explain a choice.

## LLM integration

ClosetCast uses the OpenAI Responses API through the `openai` Python SDK. The model turns closet photos into editable tags, parses itinerary and event text into structured records, and recommends or revises outfits with explanations. For outfit planning, the application gathers the facts first and passes them to the model in a structured request.

### How ClosetCast gathers context for outfit planning

Add your clothes in **Closet** and set your home city, temperature sensitivity, and preferences in **Profile**. ClosetCast ranks owned items using preferences and outfit ratings, then sends item IDs, descriptions, and relevant attributes such as warmth, formality, and rain suitability.

- **Today and Tomorrow:** Use the profile's home city or a city the user selects for this request. Fetch weather for the chosen day, account for the user's temperature sensitivity, and include recent wears and any plans the user enters. [Daily planning](src/closetcast/services/daily.py)
- **Occasions:** Start with the confirmed event date, location, dress code, and indoor or outdoor setting. Add the forecast, dress-code guidance, and any place norms available from a venue lookup. [Occasion planning](src/closetcast/services/occasion.py)
- **Trips:** Start with the reviewed itinerary. Resolve each day's city or cities, look up weather and place norms, and include planned activities. A deterministic optimizer chooses candidate clothes using the trip's re-wear rules before the model proposes an outfit for each day. [Trip context](src/closetcast/services/trip_context.py) · [Trip planning](src/closetcast/services/trip_planning.py)

The model returns outfit item IDs and explanations. The application checks the structured output against the closet and applicable outfit rules before saving it. Python builds the packing checklist and calculates gaps by comparing the plan's needs with the closet.

## Scope and feasibility

ClosetCast runs locally as a FastAPI web app with server-rendered pages. Its eight MVP features are (1) a digital closet with AI photo tagging, (2) a style profile with outfit ratings, (3) daily outfits from live weather, (4) an occasion planner that interprets dress codes, (5) a trip planner that reads an itinerary and plans each day, (6) a packing optimizer that accounts for luggage capacity, (7) a gap finder that explains what to buy with search links, and (8) plain-language refinement.

The app serves one local user and uses free weather and place data sources. OpenAI is the paid service used for AI features. The MVP excludes price comparison and scraping, checkout, virtual try-on, a mobile app, email or calendar import, and user accounts. [Product vision](docs/vision.md) · [Technical environment](docs/technical-environment.md)

AI-DLC Inception split the work into four units of work, built in order during Construction ([`unit-of-work.md`](aidlc-docs/inception/application-design/unit-of-work.md)):

| Planned | Actual | Work |
| --- | --- | --- |
| Nov 17 – Nov 24 | Nov 17 – Nov 23 | AI-DLC Inception as a team |
| Nov 25 – Nov 30 | Dec 11 – Dec 12 | **U1 Foundation & Agent Core**: app skeleton, database, LLM client, agent loop, weather/geocoding tools |
| Dec 1 – Dec 5 | Dec 12 – Dec 13 | **U2 Closet, Profile & Gaps** and **U3 Daily, Occasion & Refine** |
| Dec 6 – Dec 11 | Dec 14 – Dec 15 | **U4 Trip, Packing & Trip Refinement** |
| Dec 12 – Dec 16 | Dec 15 – Dec 16 | Build and Test, evaluation against our success metrics, demo video and presentation |

Exact stage dates and approvals are in [`aidlc-state.md`](aidlc-docs/aidlc-state.md).

## Collaboration plan

- **Meetings:** twice a week, ~90 minutes, on Tuesdays and Thursdays during and after class, with Zoom as backup. The first meeting is dedicated to the problem, users and why an LLM fits.
- **AI-DLC sessions:** one member drives the coding agent with the screen shared. Design decisions and approvals are recorded in `aidlc-docs/audit.md`.
- **Between meetings:** an iMessage group chat for quick questions; GitHub Issues for tasks. Everyone reads newly generated AI-DLC documents before the next session.
- **Construction:** each member owns AI-DLC units of work: **U1** Foundation & Agent Core (whole team), **U2** Closet, Profile & Gaps (May Wu), **U3** Daily, Occasion & Refine (Katherine Yang), and **U4** Trip, Packing & Trip Refinement (Emma Dai). The unit owner drives that unit's AI-DLC session, works on a feature branch, and gets PRs reviewed by a teammate before merging to `main` (exception: the U4 PR was merged on Dec 15 at the owner's request before a GitHub review; teammates judged its live scenarios). Everyone shares testing, the demo video and the presentation.

## Project status (Dec 15, 2026)

All four units are built, approved and merged to `main`. The AI-DLC workflow is **complete**: Build and Test was approved on Dec 15, 2026 (Operations is a placeholder in AI-DLC v1.0.1). Instructions and results are in [`aidlc-docs/construction/build-and-test/`](aidlc-docs/construction/build-and-test/build-and-test-summary.md).

- **Tests:** 1,152 passed (unit, integration and property-based), with 96.7% coverage (98.1% for `domain/`, 95.3% for `tools/`); ruff and mypy strict pass; `pip-audit` finds no known vulnerabilities. CI runs the same quality gate on every push.
- **Live checks with real OpenAI calls** (run by hand, medians of 5 runs):

  | Request | Median | Target |
  | --- | --- | --- |
  | Trip itinerary parse (7 days) | 5.9 s | 10 s |
  | Trip plan (7 days, 2 cities) | 54.6 s | 90 s |
  | Trip refinement | 3.4 s | 30 s |

  10 of 10 sample itineraries planned without problems; the adversarial itinerary was handled safely; the judged trip scenarios were passed by May Wu and Katherine Yang. U3 results are in [`u3-daily-occasion-refine/code/`](aidlc-docs/construction/u3-daily-occasion-refine/code/).
- **Success metrics:** photo tagging got category and main color right for **52 of 60 photos (86.7%, target 85%)**; all 8 misses were neighboring colors such as white and beige, and every category was right. The team reported a **4.5/5** average for "would wear this" (target 4.0). [Measurement plan and results](aidlc-docs/construction/build-and-test/success-metrics-plan.md)
- **Known limit:** dates use the computer's timezone; in Codespaces start the app with `TZ=` (see [Dates and timezone](#dates-and-timezone)).

## Running ClosetCast

ClosetCast is a local web app for one user. The server always binds to `127.0.0.1`; it is never exposed on your network.

### Setup

1. Install [uv](https://docs.astral.sh/uv/) (Python 3.12 is installed by uv from `.python-version`).
2. Install the locked dependencies: `uv sync --locked`
3. Copy the settings file: `cp .env.example .env`. `.env` is gitignored; never commit it or paste its contents anywhere.
4. To enable AI features, follow the [OpenAI API setup](#openai-api-setup). You can open the app and browse saved plans with AI features disabled.
   - Optional, for development without a key: `OPENAI_BASE_URL` can point to an AI server on this computer, for example [Ollama](https://ollama.com) at `http://127.0.0.1:11434/v1`, with `OPENAI_MODEL_FAST` set to a local vision model. Only OpenAI and this computer are accepted, and your OpenAI key is never sent to a local address.
5. **Laptops:** check that full-disk encryption is on (FileVault on macOS, BitLocker or Device Encryption on Windows, LUKS on Linux). `data/` holds your closet photos and plans.

### OpenAI API setup

For ClosetCast, we created an API key on OpenAI Platform and set a spending cap for development and testing.

1. Sign in to OpenAI Platform and enable API billing. Select your project, then choose **Create new secret key**. [OpenAI Platform API keys](https://platform.openai.com/api-keys)
2. Copy the key when it appears and set `OPENAI_API_KEY` in your local `.env`.
3. In the project's **Limits** settings, set the monthly spend limit and enable hard enforcement to stop requests once the tracked limit is reached. OpenAI notes that enforcement can take time to apply. [OpenAI project spend controls](https://help.openai.com/en/articles/9186755-managing-projects-in-the-api-platform#set-spend-limits-and-alerts)

### Run

```bash
uv run closetcast
```

Open <http://127.0.0.1:8000> (or the port set in `PORT`). Invalid settings stop the app with a message that names the setting, never its value. `/health` reports `ok` or `degraded`.

### What works today

| Page | What you can do | Needs AI |
| --- | --- | --- |
| **Closet** (`/closet`) | Upload up to 20 photos at once and have them tagged; review and edit tags; add items by hand; filter; delete | Only for tagging photos |
| **Profile** (`/profile`) | Home city, temperature sensitivity, units, styles, colors, colors to avoid, comfort rules | No |
| **Gaps** (`/gaps`) | What to buy for upcoming plans, most useful first, with web search links | No |
| **Today** (`/today`) | An outfit for today or tomorrow from your closet and the forecast, with an alternative; optional plans text and another city (this time only); Regenerate; "Change this outfit"; rate; "I wore this" (today only) | Yes, to plan; saved outfits open without AI |
| **Occasions** (`/occasions`) | Describe an event, check the details the AI read, then get one outfit with dress-code guidance (18 curated guides, or labeled low-confidence guidance), recommendations for the venue, and to-buy cards; refine it later | Yes, to read and plan; saved plans open without AI |
| **Trips** (`/trips`) | Paste an itinerary or upload a PDF (up to 14 days, several cities, travel days), check and correct the days, choose your luggage, then get an outfit for every day with the weather and place recommendations, a packing checklist that fits the luggage and "Buy before you go". Change re-wear rules or luggage and re-plan; "Change this plan" in plain language (only the days you name change); refresh the weather; see and restore the previous version | Yes, to read and plan (planning runs in the background with a progress bar); saved trips open without AI |

The gaps page uses the to-buy needs of your saved daily, occasion and trip plans.

Before the first AI request, the app shows what is sent to OpenAI and other services and asks you to accept it. The notice changed (version 2) when venue lookups were added, so it is shown again once.

### External services

| Service | Used for | What is sent |
| --- | --- | --- |
| OpenAI | Photo tagging, outfits, reading event descriptions and itineraries, trip plans | See the privacy notice: tags, closet descriptions, profile, plans text, event details, itinerary text (from a PDF, only its text). No photos are sent for outfits or trips |
| [Open-Meteo](https://open-meteo.com) | City lookup, forecasts, typical weather | City names and coordinates |
| [OpenStreetMap Nominatim](https://nominatim.openstreetmap.org) | Identifying an event's venue or the places in a trip (for example a place of worship) | The venue or place name and city. At most 1 request a second, results cached for 30 days |

If Nominatim is unavailable, the plan still goes ahead with general guidance labeled "General guidance (place not identified)".

### Dates and timezone

"Today" is the date on the computer running ClosetCast. GitHub Codespaces runs in UTC, so in a codespace start the app with your timezone. A timezone setting (`CLOSETCAST_TIMEZONE`) was designed but is left as future work:

```bash
TZ=America/New_York uv run closetcast
```

### Develop without an OpenAI key (Ollama)

1. Install [Ollama](https://ollama.com), start it, and download a vision model that fits your computer.
2. Change these lines in `.env`, then restart ClosetCast:
   ```bash
   OPENAI_BASE_URL=http://127.0.0.1:11434/v1
   OPENAI_MODEL_FAST=<name of your local vision model>
   OPENAI_MODEL_AGENT=<name of your local model>
   OPENAI_TIMEOUT_FAST_S=120
   ```
3. To go back to OpenAI, remove or comment out the same four lines.

Local models are slower and tag less accurately. The accuracy target is judged on the OpenAI model.

### GitHub Codespaces

1. In the codespace terminal, set the trusted origin from the codespace's own variables:
   ```bash
   echo "TRUSTED_ORIGIN=https://${CODESPACE_NAME}-8000.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN}" >> .env
   ```
   It must be the exact HTTPS URL of the forwarded port: no path, no trailing slash, no wildcard. Requests with any other `Host` or `Origin` are rejected.
2. Run `uv run closetcast` and open the forwarded port from the **Ports** tab.
3. **Keep port 8000's visibility Private** (the default). Never set it to Public or to your organization: Private means only you, signed in to GitHub, can reach it. Check with `gh codespace ports`.
4. Data at rest: in a codespace, `data/` (photos, plans, logs) is stored in GitHub's environment, not on your laptop. Use only photos and plans you are comfortable storing there, and delete the codespace when you no longer need it.

### Backup and restore of `data/`

Everything ClosetCast stores is in `DATA_DIR` (default `data/`): the SQLite database `closetcast.db`, uploaded images and `logs/`.

- **Back up:** stop the app (Ctrl+C), then copy the whole folder, e.g. `cp -a data "closetcast-backup-$(date +%Y%m%d)"`. Stopping first makes sure the database and its WAL file are consistent.
- **Restore:** stop the app, replace `data/` with the backup copy, start the app again.
- Keep backups somewhere encrypted; they contain your photos.

### Quality gate (also run by CI on every pull request and push to `main`)

```bash
uv run ruff check src tests
uv run ruff format --check src tests
uv run mypy --strict src tests
HYPOTHESIS_PROFILE=ci uv run pytest --cov            # fails under 60% overall
uv run coverage report --include="src/closetcast/domain/*" --fail-under=80
uv run coverage report --include="src/closetcast/tools/*" --fail-under=80
```

Tests use a fake LLM and fake HTTP: they need no key and make no network calls.

### Live smoke test (Checkpoint 1)

Makes a few small real calls to OpenAI and Open-Meteo with the key in your `.env` (cost: a few cents). Never run in CI.

```bash
RUN_LIVE_TESTS=1 uv run pytest -m live tests/live/test_smoke.py
```

It prints the latency of each check and writes `data/live-smoke-results.json` (check names, outcomes, latency and model names only; no key, prompt or response content).

Run each live module on purpose, by name: `pytest -m live tests/live` runs all of them, including the U3 modules below, which make many more AI calls.

### U3 live checks (Checkpoint 3)

Real OpenAI calls with the key in your `.env`; weather and Nominatim are faked, and the closet and profile are synthetic. Never run in CI. Add `-s` to see the printed results.

| Command | What it runs | OpenAI calls |
| --- | --- | --- |
| `RUN_LIVE_TESTS=1 uv run pytest -m live tests/live/test_u3_timing.py -s` | 5 runs each of daily outfit, refinement, event parsing and occasion plan; medians and token counts | About 20 to 35 |
| `RUN_LIVE_TESTS=1 uv run pytest -m live tests/live/test_u3_scenarios.py -s` | The 20 weather situations (0 saved outfits may break a weather rule) and 8 scenarios for a teammate to judge | About 30 to 60 |
| `RUN_LIVE_TESTS=1 uv run pytest -m live tests/live/test_u3_places_live.py` | One real Nominatim lookup of the Sagrada Família | None |

They print item IDs, codes, timings and token counts only, never prompts or response text.

### U4 live checks (Checkpoint 4)

Real OpenAI calls with the key in your `.env`; the closet (40 invented items) and profile are synthetic. Never run in CI. Add `-s` to see the printed results.

| Command | What it runs | OpenAI calls |
| --- | --- | --- |
| `RUN_LIVE_TESTS=1 uv run pytest -m live tests/live/test_u4_timing.py -s` | 5 runs of an invented 7-day Barcelona and Valencia trip with the **real** weather, geocoding and Nominatim: parse, plan and refine medians, token, day and place counts | About 15 to 30 |
| `RUN_LIVE_TESTS=1 uv run pytest -m live tests/live/test_u4_scenarios.py -s` | The 10 sample itineraries once each, 5 scenarios for a teammate to judge, and the adversarial itinerary; weather and places faked | About 27 to 54 |

They print item IDs, item tags, flags, counts and timings only, never prompts or response text. Results from Dec 15, 2026: [`live-results.md`](aidlc-docs/construction/u4-trip-packing-refine/code/live-results.md).

### Tagging accuracy check

Measures how often the AI gets both the category and the main color right. The target is 85%, which is 51 of 60 photos. Run it by hand; it calls the configured AI once or twice per photo and never runs in CI.

1. Put the photos in `test-photos/` at the repository root. The folder is gitignored because this repository is public: **share the photos privately and never commit them.** Use photos without people in them.
2. Add one line per photo to [`scripts/tagging_labels.csv`](scripts/tagging_labels.csv), for example `jacket-01.jpg,outerwear,navy`. This file is committed, so don't put names or other personal details in file names.
   - Category: `top`, `bottom`, `dress`, `outerwear`, `shoes`, `accessory`
   - Primary color: `black`, `white`, `grey`, `navy`, `blue`, `light_blue`, `green`, `olive`, `red`, `burgundy`, `pink`, `purple`, `yellow`, `orange`, `brown`, `beige`
3. Run:
   ```bash
   uv run python scripts/evaluate_tagging.py
   ```

It prints the score, every mistake and the model name, and writes the totals to `data/tagging-accuracy.json`. If the AI is unavailable or rejects the key, it stops without a score.

### Supply chain

- Dependency audit (before each milestone, and in CI):
  ```bash
  uv export --locked --no-emit-project --format requirements-txt > /tmp/requirements.txt
  uv run pip-audit --strict --disable-pip --requirement /tmp/requirements.txt
  ```
- CycloneDX SBOM (at each milestone):
  ```bash
  uv export --locked --no-emit-project --format requirements-txt > /tmp/requirements.txt
  uv run cyclonedx-py requirements /tmp/requirements.txt --of JSON -o closetcast-sbom.cdx.json
  ```
- Front-end libraries (HTMX, Pico CSS) are vendored with recorded checksums: [`src/closetcast/web/static/vendor/VENDORED.md`](src/closetcast/web/static/vendor/VENDORED.md).

## Repository structure

```text
README.md                  # This file
CLAUDE.md, AGENTS.md       # AI-DLC v1.0.1 core workflow for Claude Code and Codex
.aidlc-rule-details/       # AI-DLC v1.0.1 stage rules (unmodified release files)
.env.example               # Placeholder settings; real keys go in a gitignored .env
pyproject.toml, uv.lock    # Project metadata and locked dependencies
.github/workflows/ci.yml   # Quality gate and dependency audit
src/closetcast/            # Application code
  domain/                  # Pure models and rules (no I/O)
  knowledge/               # Curated dress-code guide and place recommendations (JSON, checked at startup)
  db/                      # SQLite tables and repositories
  tools/                   # Geocoding, weather, photo tagging, closet search, style profile, search links,
                           # dress-code guidance, venue lookup, event and itinerary parsing
  agent/                   # LLM client, agent engine, tool registry, use cases, prompts
  jobs/                    # Background job runner
  services/                # Closet, tagging, profile, gaps, AI status, privacy notice, health, context builder,
                           # daily outfits, occasions, refinement, trips (context, planning job, versions)
  security/                # Middleware and upload handling
  api/                     # JSON routes and error responses
  web/                     # Page routes, templates, static files
tests/                     # unit/, integration/, live/, plus fakes, strategies and support
scripts/                   # Tagging accuracy check and its label file
docs/
  vision.md                # Input to AI-DLC
  technical-environment.md # Input to AI-DLC
aidlc-docs/                # Generated by AI-DLC
  audit.md                 # Every question, answer and approval, with timestamps
  aidlc-state.md           # Stage progress (completed / skipped / in progress)
  inception/               # Requirements, user stories, plans, application design
  construction/            # Per-unit design, code summaries and plans; build-and-test/ instructions and results
```

Application code lives at the repo root (`src/`, `tests/`), never inside `aidlc-docs/`. There are no database migration scripts: tables are created at startup.
