# CloudCredit Lead Intelligence

**CloudCredit Lead Intelligence** is an automated, AI-powered lead discovery and intelligence platform that monitors **LinkedIn**, **Quora**, and **Reddit** to identify founders, startups, engineers, and businesses actively seeking **AWS credits**, **AWS startup credits**, **AWS Activate**, **free cloud credits**, **Google Cloud (GCP) credits**, **Microsoft Azure / Founders Hub credits**, and **cloud infrastructure support**.

> **Scope & Future Phase Note**: This repository is exclusively a Cloud Credit Lead Discovery & Intelligence Platform. **Future phase: email marketing, NOT in the current scope** (possible future phase, not part of the current project).

---

## 5-Step System Flow

1. **Automated Crawler**: Discovers candidate posts across Reddit (official PRAW API), LinkedIn (compliant public SERP search + manual CSV/JSON import), and Quora (public SERP search + optional `robots.txt`-checked Playwright enrichment), or deterministic `MockCrawler` in `DEMO_MODE`.
2. **Keyword & Intent Detection**: Loads active keywords from the database at the start of every run; executes a two-stage filter (Stage 1 cheap rule-based keyword + buyer-intent pattern pre-filter, followed by Stage 2 LLM intent confirmation).
3. **AI Lead Extraction & Scoring**: Uses a provider-agnostic LLM adapter (`gemini`, `anthropic`, `openai`, or `mock`) with versioned few-shot prompts, Pydantic validation, 3× invalid-JSON retry, zero-hallucination rules (`null` when name/company is unstated), multi-cloud classification (`AWS`, `GCP`, `AZURE`), and `HOT` / `WARM` / `COLD` scoring.
4. **Central Lead Database**: Deduplicates by normalized `source_url` and SHA-256 `content_hash`, stores leads with indexed query columns and full `raw_llm_output` audit payloads in PostgreSQL (with SQLite fallback for local development).
5. **Admin Dashboard & Lead Export**: Provides KPI analytics, interactive charts, server-side search/filtering, lead triage drawer, crawler scheduling controls, and formatted CSV / Excel (`.xlsx`) exports.

---

## Architecture Diagram

```mermaid
flowchart LR
    subgraph Sources["Social & Search Sources"]
        RD["Reddit (PRAW API)"]
        LI["LinkedIn (SerpAPI / Manual Import)"]
        QU["Quora (SerpAPI / Playwright)"]
        MK["MockCrawler (DEMO_MODE)"]
    end

    subgraph Pipeline["Discovery & AI Intelligence Pipeline"]
        KE["KeywordEngine (DB Terms)"]
        IF1["Stage 1 IntentFilter (Rules)"]
        DD["LeadDeduplicator (URL + SHA-256)"]
        LLM["LLM Adapter (Gemini / Claude / OpenAI / Mock)"]
        CL["CloudClassifier & LeadScorer"]
    end

    subgraph Storage["Persistence & Scheduling"]
        DB[("PostgreSQL / SQLite")]
        AP["APScheduler (Interval / Cron)"]
    end

    subgraph UI["FastAPI + Next.js 14 Admin UI"]
        API["FastAPI REST API + JWT Auth"]
        DASH["Dashboard (KPIs + Recharts)"]
        LEADS["Leads Table + Detail Drawer + CSV/XLSX"]
        SET["Crawler Settings + Run History"]
    end

    Sources --> KE
    KE --> IF1
    IF1 --> DD
    DD --> LLM
    LLM --> CL
    CL --> DB
    AP --> Sources
    DB --> API
    API --> DASH
    API --> LEADS
    API --> SET
```

---

## Module Feature List

| Module | Responsibilities |
| :--- | :--- |
| **Social Crawlers** (`/backend/app/crawlers`) | `BaseCrawler` shared rate limiting, exponential backoff, `Retry-After` handling, configurable `User-Agent`; `RedditCrawler` (`r/all` + 10 targeted subreddits + comments); `LinkedInCrawler` (SerpAPI + manual import); `QuoraCrawler` (SerpAPI + `robots.txt`-aware Playwright); `MockCrawler` (`DEMO_MODE`). |
| **Keyword Engine** (`/backend/app/services/keyword_engine.py`) | Seeds 10 starter cloud-credit terms on first run; DB-backed CRUD (`term`, `cloud_tag`, `platform_scope`, `is_active`); variation-aware matching (case, hyphens, pluralization, reversed proximity); reloads active terms on every crawl. |
| **2-Stage Intent Filter** (`/backend/app/services/intent_filter.py`) | Stage 1 rule-based filter discards non-intent noise and promo spam before LLM calls while recording `keyword_matched`; Stage 2 confirms `is_relevant_lead`. |
| **AI Extractor, Scorer & Classifier** | Provider-agnostic LLM adapters (`GeminiAdapter`, `AnthropicAdapter`, `OpenAIAdapter`, `MockLLMAdapter`), versioned few-shot prompts (`prompts.py`), 3× retry + Pydantic schema enforcement (`ai_extractor.py`), `HOT`/`WARM`/`COLD` rubric (`scorer.py`), multi-cloud detection & cross-check (`cloud_classifier.py`). |
| **Deduplication & Pipeline** | `LeadDeduplicator` checks normalized URLs (stripping `utm_*` & fragments) and SHA-256 `content_hash` in-batch and in-DB; `process_raw_posts` orchestrates end-to-end execution. |
| **Scheduler** (`/backend/app/services/scheduler.py`) | APScheduler inside FastAPI lifespan supporting `1h`, `6h`, `12h`, `24h`, and 5-field cron; live rescheduling on settings save; `asyncio.Lock` prevents overlapping runs; isolated per-platform error handling. |
| **Export Service** (`/backend/app/services/exporter.py`) | Exports currently filtered leads to CSV or formatted `.xlsx` (styled header, auto-widths, frozen `A2`, auto-filter, color-coded `Score` cells). |
| **Frontend Admin UI** (`/frontend`) | Next.js 14 App Router, TypeScript, Tailwind CSS, shadcn/ui primitives, Recharts, TanStack Table, TanStack Query, Framer Motion; Light & Dark themes; Dashboard, Leads, and Crawler Settings pages. |

---

## Setup Instructions

### Option 1: Docker Compose (Recommended Full Stack — PostgreSQL + API + Web)

`docker-compose.yml` starts PostgreSQL 16, the FastAPI backend (automatically applying Alembic migrations and seeding 165+ demo leads when `DEMO_MODE=true` and the database is empty), and the Next.js 14 frontend.

```bash
# 1. Create environment file
cp .env.example .env
# Edit .env and set JWT_SECRET_KEY, POSTGRES_PASSWORD, and ADMIN_PASSWORD

# 2. Start postgres, api, and web
docker compose up --build -d
```

Services will be available at:
- **Web Dashboard**: `http://localhost:3000`
- **API & Swagger Docs**: `http://localhost:8000/docs`
- **Health Check**: `http://localhost:8000/health`

### Option 2: Local Development (SQLite Fallback)

#### Backend
```bash
cp .env.example .env
# Keep USE_SQLITE=true and DEMO_MODE=true in .env; set JWT_SECRET_KEY and ADMIN_PASSWORD

cd backend
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# Linux / macOS:     source .venv/bin/activate

pip install -r requirements.txt
alembic upgrade head
python -m app.db.seed_leads
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

#### Frontend
```bash
cd frontend
npm install
# Create frontend/.env.local with: NEXT_PUBLIC_API_URL=http://127.0.0.1:8000
npm run dev
```

---

## Environment Variables Reference

| Variable | Required | Default | Description |
| :--- | :--- | :--- | :--- |
| `APP_ENV` | No | `development` | Runtime environment (`development`, `staging`, `production`, `test`) |
| `DEMO_MODE` | No | `false` | Set `false` for real-only live mode (never uses `MockCrawler` or `MockLLMAdapter`); set `true` only for local offline demos |
| `PUBLIC_LIVE_FALLBACK` | No | `false` | Keep `false` to require official PRAW / SerpAPI credentials |
| `LEAD_WINDOW_HOURS` | No | `24` | Rolling window in hours (strictly drops posts without dates or older than `now - LEAD_WINDOW_HOURS`) |
| `REDDIT_MAX_POSTS_PER_KEYWORD` | No | `200` | Max Reddit submissions fetched per keyword across `r/all` + target subreddits |
| `SERP_MAX_PAGES` | No | `5` | Max SerpAPI search pages per keyword (`tbs=qdr:d`) |
| `MAX_POSTS_PER_RUN_DEFAULT` | No | `200` | Default max candidate posts processed per platform run |
| `CRAWLER_DEFAULT_FREQUENCY` | No | `1h` | Default scheduler interval (`1h` = hourly) |
| `USE_SQLITE` | No | `true` | Enables SQLite (`SQLITE_URL`) for local development; `false` in Docker Compose |
| `SQLITE_URL` | Conditional | `sqlite:///./cloudcredit_dev.db` | SQLite connection URI when `USE_SQLITE=true` |
| `DATABASE_URL` | Conditional | — | PostgreSQL URI (`postgresql+psycopg://...`) when `USE_SQLITE=false` |
| `POSTGRES_USER` | Docker | `cloudcredit` | PostgreSQL container username |
| `POSTGRES_PASSWORD` | Docker | `change_me_postgres_password` | PostgreSQL container password |
| `POSTGRES_DB` | Docker | `cloudcredit` | PostgreSQL database name |
| `JWT_SECRET_KEY` | **Yes** | — | Secret key (>=16 chars) used to sign JWT access tokens |
| `JWT_ALGORITHM` | No | `HS256` | JWT signing algorithm |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | No | `60` | JWT expiration window in minutes |
| `ADMIN_EMAIL` | **Yes** | — | Initial admin login email seeded idempotently on startup |
| `ADMIN_PASSWORD` | **Yes** | — | Initial admin password seeded on startup |
| `LLM_PROVIDER` | No | `gemini` | Active AI vendor (`gemini`, `anthropic`, `openai`) when `DEMO_MODE=false` |
| `LLM_MODEL` | No | provider default | Optional explicit model override |
| `GEMINI_API_KEY` | Conditional | — | Required when `DEMO_MODE=false` and `LLM_PROVIDER=gemini` |
| `ANTHROPIC_API_KEY` | Conditional | — | Required when `DEMO_MODE=false` and `LLM_PROVIDER=anthropic` |
| `OPENAI_API_KEY` | Conditional | — | Required when `DEMO_MODE=false` and `LLM_PROVIDER=openai` |
| `REDDIT_CLIENT_ID` | Conditional | — | PRAW Reddit app client ID for live Reddit crawling |
| `REDDIT_CLIENT_SECRET` | Conditional | — | PRAW Reddit app client secret for live Reddit crawling |
| `REDDIT_USER_AGENT` | No | `CloudCreditLeadIntelligence/0.1` | Reddit API User-Agent string |
| `SERP_API_KEY` | Conditional | — | SerpAPI key for compliant LinkedIn & Quora public search |
| `CRAWLER_USER_AGENT` | No | `CloudCreditLeadIntelligence/0.1 (+https://cloudcredit.io)` | HTTP User-Agent for public search/robots checks |
| `ENABLE_PLAYWRIGHT` | No | `false` | Enables optional `robots.txt`-checked Playwright fetch on Quora pages |
| `RATE_LIMIT_REQUESTS_PER_MINUTE` | No | `60` | API rate-limit configuration |
| `CRAWLER_RATE_LIMIT_DELAY_SECONDS` | No | `2.0` | Minimum delay between outbound crawler requests |
| `CRAWLER_MAX_RETRIES` | No | `3` | Retry budget with exponential backoff |
| `CORS_ORIGINS` | No | `http://localhost:3000,http://127.0.0.1:3000` | Allowed frontend origins |
| `LOG_LEVEL` / `LOG_FORMAT` | No | `INFO` / `console` | Logging verbosity and output (`console` or `json`) |
| `NEXT_PUBLIC_API_URL` | Frontend | `http://localhost:8000` | Backend API URL used by Next.js client |

---

## Obtaining API Keys

- **Reddit (PRAW)**: Sign in to Reddit, visit `https://www.reddit.com/prefs/apps`, click **create another app...**, choose **script**, and copy the client ID and secret into `REDDIT_CLIENT_ID` / `REDDIT_CLIENT_SECRET`.
- **Google Gemini**: Generate an API key in Google AI Studio (`https://aistudio.google.com/apikey`), set `LLM_PROVIDER=gemini` and `GEMINI_API_KEY=...`.
- **Anthropic Claude**: Create an API key in the Anthropic Console (`https://console.anthropic.com/`), set `LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY=...`.
- **OpenAI**: Create an API key in the OpenAI Platform (`https://platform.openai.com/api-keys`), set `LLM_PROVIDER=openai` and `OPENAI_API_KEY=...`.
- **SerpAPI (LinkedIn & Quora Public Search)**: Register at `https://serpapi.com/` and copy your key to `SERP_API_KEY` (set `DEMO_MODE=false` when ready to run live crawls).

---

## Using Each Page

1. **Dashboard (`/`)**:
   - View 6 KPI cards (`Total Leads`, `Hot Leads`, `Warm Leads`, `Cold Leads`, `New Today`, `Crawler Status`) and 5 charts (`Leads Discovered Over Time`, `Leads by Platform`, `Cloud Provider Demand`, `Score Distribution`, `Top Matched Keywords`).
   - Use the top-right **Date range** picker to filter dashboard metrics, click **Run crawler now** for an immediate crawl, or click any row in **Latest Hot Leads** to open its detail drawer.
2. **Leads (`/leads`)**:
   - Search and filter by **Platform**, **Cloud Provider**, **Keyword**, **Score**, **Status**, and **Date range** (all persisted in the URL query string).
   - Toggle table density or visible columns, update `Status` inline, click any row to inspect the full post/AI rationale and edit notes in the side drawer, or download the currently filtered view via **Export CSV** / **Export Excel**.
3. **Crawler Settings (`/settings`)**:
   - Add, inline-edit, enable/disable, or delete keywords tagged with a cloud provider (`AWS`, `GCP`, `AZURE`, `GENERAL`) and scoped to specific platforms or `ALL`.
   - Select preset crawl intervals (`1h`, `6h`, `12h`, `24h`) or enter a 5-field custom cron expression with live preview, toggle individual platforms (with credential/demo hints), save settings to reschedule immediately without restart, trigger manual runs, and inspect expandable run history.

---

## API Overview

Interactive Swagger OpenAPI documentation is available at **`/docs`** (`http://localhost:8000/docs`). All routes except `GET /health` and `POST /auth/login` require a Bearer JWT token.

- `GET /health` — Service & database connectivity check
- `POST /auth/login` & `GET /auth/me` — Admin JWT login (JSON & OAuth2 form) and profile
- `GET /leads`, `GET/PATCH/DELETE /leads/{id}`, `POST /leads/import` — Lead search/filtering, triage updates, deletion, and CSV/JSON import
- `GET /stats` — Filtered lead statistics, daily trends, and top keywords
- `GET/POST/PATCH/DELETE /keywords` — Tracked keyword management
- `GET/PUT /settings/crawler` — Schedule, platform toggles, limits, and keyword state
- `POST /crawler/run`, `GET /crawler/runs`, `GET /crawler/status`, `GET /api/crawler/check-keys` — Manual crawl execution, paginated history (`fetched`, `filtered_out`, `dropped_old`, `leads_created`, `duplicates_skipped`), live lock status, and API key verification (`python -m scripts.check_keys`)
- `GET /export?format=csv|xlsx` — Filtered CSV and formatted `.xlsx` workbook downloads

---

## Platform Access, Limitations & Compliance

- **Reddit**: Uses the official Reddit Data API via `PRAW` across site-wide search (`r/all`) and 10 targeted subreddits (`r/aws`, `r/AWSCertifications`, `r/startups`, `r/SaaS`, `r/devops`, `r/googlecloud`, `r/azure`, `r/Entrepreneur`, `r/indiehackers`, `r/learnprogramming`).
- **LinkedIn**: Does **not** automate logged-in scraping or scrape private profiles/feeds. Public posts are discovered compliantly via SerpAPI (`site:linkedin.com/posts`), subject to search-engine indexing limits; admins can also ingest LinkedIn leads directly via `POST /leads/import` (CSV/JSON).
- **Quora**: Uses SerpAPI (`site:quora.com`) plus optional Playwright enrichment on public pages gated by `robots.txt` (`RobotFileParser`) and configurable rate limits.
- **Compliance**: Respects platform Terms of Service, `robots.txt`, rate limits, exponential backoff, and collects publicly available post data only. When connector API keys are absent in live mode, crawls log a warning, record a `SKIPPED` entry in `crawler_runs`, and never crash. In `DEMO_MODE=true`, deterministic mock crawlers and `MockLLMAdapter` operate offline.

---

## Testing

### Backend (Unit, Pipeline, API & Scheduler Tests)
```bash
cd backend
pytest -v
```

### Frontend (TypeScript, ESLint & Production Build)
```bash
cd frontend
npm run typecheck
npm run lint
npm run build
```

### Playwright Multi-Device E2E, Accessibility & Visual Regression
```bash
# Ensure backend (:8000) and production frontend (:3000) are running, then:
cd frontend
npm run test:e2e

# Regenerate per-device screenshot baselines when UI intentionally changes:
npm run test:e2e:update
```

The Playwright suite (`frontend/playwright.config.ts` and `frontend/tests/device-qa.spec.ts`) runs all end-to-end flows, `@axe-core/playwright` WCAG 2.1 AA audits, `scrollWidth <= innerWidth` assertions, `>= 44px` touch target checks, and visual snapshot baselines across all 13 desktop, tablet, and smartphone projects. Full test metrics and Lighthouse results are documented in [DEVICE_QA_REPORT.md](./DEVICE_QA_REPORT.md).

---

## Supported Devices & Browsers

| Platform / OS | Browser Support (Latest 2 Versions) | Verified Viewport Coverage |
| :--- | :--- | :--- |
| **Windows 10 / 11** | Chrome, Edge, Firefox | `1920×1080`, `1366×768`, `912×1368` (Surface Pro touch), 100%–175% DPI scaling, High Contrast (`forced-colors`) |
| **macOS** | Chrome, Edge, Firefox, Safari | `1440×900`, `1366×768`, `1920×1080` |
| **Linux** | Chrome, Firefox | `1920×1080`, `1366×768` |
| **iOS & iPadOS** | Safari (`ios_saf`) | iPhone SE (`320px` & `375px`), iPhone 15 Pro Max (`430px`), iPad Portrait (`810px`) & Landscape (`1080px`), iPad Pro (`834px`) |
| **Android** | Chrome for Android, Samsung Internet | Pixel 7 (`412×839`), Samsung Galaxy S24 (`360×780`) |

---

## Installing as a PWA

CloudCredit Lead Intelligence provides a Web App Manifest (`frontend/public/manifest.webmanifest`) and a static-asset-only Service Worker (`frontend/public/sw.js`). Authenticated API responses are never cached.

- **Windows (Edge / Chrome)**: Open the dashboard in Edge or Chrome, click the **Install app** icon in the address bar (or browser menu -> **Apps -> Install this site as an app**), and confirm.
- **Android (Chrome / Samsung Internet)**: Open the app over HTTPS or `localhost`, open the browser menu (`⋮`), and tap **Install app** or **Add to Home screen**.
- **iOS / iPadOS (Safari)**: Open the app in Safari, tap the **Share** button (`↑`), scroll down, and tap **Add to Home Screen**.

---

## Responsive Design Decisions

- **Adaptive Navigation**: Desktop (`>= 1024px`) renders a collapsible sidebar (`Ctrl+K` / `Cmd+K` search shortcut); tablets (`768px–1023px`) default to an expandable icon rail; phones (`< 768px`) render a fixed bottom tab bar plus an off-canvas navigation drawer with safe-area padding (`env(safe-area-inset-*)`).
- **Cards vs. Sticky Tables**: Leads and Run History switch between touch-friendly card lists (`< 768px`) and keyboard-focusable horizontally scrollable tables (`tabIndex={0}`, sticky selection column) on tablets and desktops.
- **Inline vs. Sheet Filters**: Filter controls appear inline on `>= 1024px` screens and move into a bottom Sheet with active-filter chips on `< 1024px` devices; filter query parameters merge synchronously so rapid updates never overwrite each other.
- **Coarse-Pointer Touch Targets**: Touch-capable viewports (`@media (pointer: coarse), (any-pointer: coarse)` and `.touch-device`) enforce `>= 44px` interactive hit targets across phones, iPads, and Surface Pro touch devices without enlarging mouse-only desktop density.
- **Progressive Performance & Accessibility**: Fonts load locally via `next/font/local` (`Inter` + `JetBrains Mono`), below-the-fold Dashboard Recharts bundles mount via `IntersectionObserver` (`DeferredDashboardCharts`) with matching skeleton dimensions, and `forced-colors` + `prefers-reduced-motion` are supported globally.

---

## Project Delivery & Timeline Note

- **Estimated Production MVP Timeline**: **3–4 weeks** depending on third-party API approvals (Reddit App registration, LLM quota tiers, SerpAPI limits) and platform indexing constraints.
- **Future Phase**: Email marketing / outbound email campaign automation is **NOT in the current scope** (possible future phase, not part of the current project).
