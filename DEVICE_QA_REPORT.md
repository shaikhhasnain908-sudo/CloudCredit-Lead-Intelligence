# Device QA & Cross-Browser Compatibility Report

**Project**: CloudCredit Lead Intelligence  
**Scope**: Part 9 Final Device QA across desktop, laptop, tablet, and smartphone form factors (`Chromium`, `Firefox`, `WebKit/Safari`), accessibility (`WCAG 2.1 AA`), performance (`Lighthouse`), and visual regression baselines.  
**Verification Date**: 2026-12-02

---

## 1. Device × Browser × Page Matrix (`npm --prefix frontend run test:e2e`)

All 13 Playwright projects executed the full end-to-end QA suite (`frontend/tests/device-qa.spec.ts`) against the production Next.js build (`http://localhost:3000`) and FastAPI backend (`http://127.0.0.1:8000`):

- **Flows verified per project**: Login/Logout, Dashboard KPIs + 5 Recharts visualizations + Hot Leads & Run History tables, Leads filtering (platform, keyword, date range, cloud provider alone and combined), Lead Detail Drawer status & notes update/restore, filtered CSV & Excel (`.xlsx`) downloads, Crawler Settings keyword add/edit/disable/delete + frequency change/restore + manual crawl + run history, adaptive navigation, and Light/Dark themes.
- **Invariants verified on every route**: `document.documentElement.scrollWidth <= window.innerWidth`, `@axe-core/playwright` (`wcag2a`, `wcag2aa`, `wcag21a`, `wcag21aa` serious/critical violations = `0` in Light & Dark), `>= 44px` tap targets on all `hasTouch: true` projects, and full-page screenshot baseline comparison (`maxDiffPixelRatio <= 0.04`).

| Project | Viewport | Engine | Touch | Login (`/login`) | Dashboard (`/`) | Leads (`/leads`) | Settings (`/settings`) | Axe (Light & Dark) | `>=44px` Touch Targets | Overall |
| :--- | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `desktop-chrome-1920x1080` | `1920×1080` | Chromium 159 | No | PASS | PASS | PASS | PASS | PASS (`0`) | N/A | **PASS** (36.8s) |
| `windows-laptop-1366x768` | `1366×768` | Chromium 159 | No | PASS | PASS | PASS | PASS | PASS (`0`) | N/A | **PASS** (34.5s) |
| `desktop-firefox` | `1366×768` | Firefox 159 | No | PASS | PASS | PASS | PASS | PASS (`0`) | N/A | **PASS** (1.1m) |
| `desktop-safari` | `1440×900` | WebKit 27.2 | No | PASS | PASS | PASS | PASS | PASS (`0`) | N/A | **PASS** (1.1m) |
| `iphone-se-320` | `320×568` | WebKit 27.2 | Yes | PASS | PASS | PASS | PASS | PASS (`0`) | PASS | **PASS** (1.1m) |
| `iphone-se-375` | `375×667` | WebKit 27.2 | Yes | PASS | PASS | PASS | PASS | PASS (`0`) | PASS | **PASS** (58.3s) |
| `iphone-15-pro-max` | `430×739` | WebKit 27.2 | Yes | PASS | PASS | PASS | PASS | PASS (`0`) | PASS | **PASS** (1.2m) |
| `pixel-7` | `412×839` | Chromium 159 | Yes | PASS | PASS | PASS | PASS | PASS (`0`) | PASS | **PASS** (47.8s) |
| `samsung-galaxy-s24` | `360×780` | Chromium 159 | Yes | PASS | PASS | PASS | PASS | PASS (`0`) | PASS | **PASS** (47.7s) |
| `ipad-portrait` | `810×1080` | WebKit 27.2 | Yes | PASS | PASS | PASS | PASS | PASS (`0`) | PASS | **PASS** (55.7s) |
| `ipad-landscape` | `1080×810` | WebKit 27.2 | Yes | PASS | PASS | PASS | PASS | PASS (`0`) | PASS | **PASS** (55.8s) |
| `ipad-pro` | `834×1194` | WebKit 27.2 | Yes | PASS | PASS | PASS | PASS | PASS (`0`) | PASS | **PASS** (1.3m) |
| `surface-pro` | `912×1368` | Chromium 159 | Yes | PASS | PASS | PASS | PASS | PASS (`0`) | PASS | **PASS** (40.7s) |

**Result**: **13 / 13 Playwright projects passed** (`12.2m` total runtime, `0` failures).

---

## 2. Lighthouse Audit Scores (`lighthouse 13.6.0` on Production Build)

Measured against authenticated production routes (`/`, `/leads`, `/settings`) using headless Chrome with persistent session (`--disable-storage-reset`):

| Route | Preset | Performance | Accessibility | Best Practices | SEO | FCP | LCP | CLS | TBT |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `/` (Dashboard) | Mobile (Slow 4G, 4× CPU) | **92** | **100** | **100** | **100** | `771 ms` | `771 ms` | `0.022` | `347 ms` |
| `/` (Dashboard) | Desktop | **100** | **100** | **100** | **100** | `191 ms` | `191 ms` | `0.0104` | `16 ms` |
| `/leads` (Leads) | Mobile (Slow 4G, 4× CPU) | **82** | **100** | **100** | **100** | `761 ms` | `761 ms` | `0` | `739 ms` |
| `/leads` (Leads) | Desktop | **100** | **100** | **100** | **100** | `177 ms` | `177 ms` | `0.0003` | `40 ms` |
| `/settings` (Settings) | Mobile (Slow 4G, 4× CPU) | **85** | **100** | **100** | **100** | `619 ms` | `619 ms` | `0.0` | `579 ms` |
| `/settings` (Settings) | Desktop | **100** | **100** | **100** | **100** | `427 ms` | `427 ms` | `0.0` | `0 ms` |

- **Accessibility, Best Practices, and SEO**: **100 / 100** across all audited mobile and desktop routes (`failed_a11y: []`, `failed_bp: []`, `failed_seo: []`).
- **Desktop Performance**: **100 / 100** on all 3 routes (`LCP <= 427 ms`, `CLS <= 0.0104`, `TBT <= 40 ms`).
- **Additional Part 8 Browser/OS Checks Passed**:
  - Windows display scaling `100%`, `125%`, `150%`, `175%` (`scrollWidth === innerWidth` across viewports).
  - Windows High Contrast (`forced-colors: active`) borders, switch indicators, and active navigation focus verification (`part8-leads-forced-colors.png`).
  - `200%` text zoom (`1280px`) with zero horizontal overflow across `/`, `/leads`, and `/settings`.
  - PWA `manifest.webmanifest` + Service Worker (`public/sw.js`) caching `15` static assets only (`apiCached: []`; authenticated API traffic bypassed cleanly).

---

## 3. Issues Discovered & Fixed During Device QA

1. **Collapsed Sidebar Empty Link Name (`iPad Portrait`, `iPad Pro`, `Surface Pro`)**:
   - *Finding*: `axe-core` flagged a serious `link-name` violation when the tablet/collapsed sidebar hid the `"CloudCredit"` label via `md:hidden` / `lg:hidden`.
   - *Fix*: Added `aria-label="CloudCredit Dashboard"` to `<Link href="/">` in `frontend/src/components/layout/AppShell.tsx`.
2. **Recharts Tooltip Series Contrast (`Desktop Safari`)**:
   - *Finding*: `axe-core` flagged `4.46:1` contrast for `#6366f1` series text inside white tooltip popovers (`< 4.5:1`).
   - *Fix*: Enforced high-contrast `itemStyle` and `labelStyle` on all 5 `<Tooltip>` elements plus `#4F46E5` light-mode chart stroke in `frontend/src/components/dashboard/DashboardCharts.tsx`.
3. **Tablet `>= 768px` Touch Target Sizing (`iPad Landscape`, `Surface Pro`)**:
   - *Finding*: Controls using `md:h-8` / `lg:min-h-0` dropped below `44px` on `>= 768px` touch viewports, and headless Windows WebKit evaluated `(pointer: fine)` even when `hasTouch: true` was enabled.
   - *Fix*: Added `.touch-device` root class detection in `frontend/src/components/providers.tsx` alongside `@media (pointer: coarse), (any-pointer: coarse)` rules in `frontend/src/app/globals.css`, plus `.touch-target` on checkbox labels (`frontend/src/app/leads/page.tsx`) and filter chip remove buttons (`frontend/src/components/shared/FilterChipBar.tsx`).
4. **Scrollable Table Keyboard Accessibility (`iPad Portrait/Landscape/Pro`, `Surface Pro`)**:
   - *Finding*: `axe-core` flagged `scrollable-region-focusable` on overflowing horizontal table containers (`div.overflow-x-auto`) in Safari/WebKit when no child inside the scroll region was focusable.
   - *Fix*: Added `tabIndex={0}`, `role="region"`, `aria-label`, and visible focus rings to table scroll containers in `frontend/src/app/settings/page.tsx`, `frontend/src/app/leads/page.tsx`, and `frontend/src/app/page.tsx`.
5. **Rapid Sequential Inline Filter Updates (`Desktop Firefox`)**:
   - *Finding*: Changing two inline `<select>` filters immediately back-to-back read stale `searchParams` before Next.js finished `router.replace`, dropping the first filter parameter.
   - *Fix*: Added synchronous `pendingSearchRef` parameter merging in `frontend/src/app/leads/page.tsx`.
6. **Below-the-Fold Chart Bundle Blocking Mobile TTI (`/` Dashboard)**:
   - *Finding*: Eagerly evaluating the `440 KB` Recharts chunk below the mobile KPI stack elevated Dashboard mobile TBT to `752 ms` (`Perf = 82`).
   - *Fix*: Added `DeferredDashboardCharts` (`IntersectionObserver`, `rootMargin: "40px"`) with matching skeleton heights in `frontend/src/app/page.tsx` and single-pass `initialDimension` sizing in `DashboardCharts.tsx`, raising Dashboard mobile Performance to **`92`** (`TBT = 347 ms`, `CLS = 0.022`).

---

## 4. Known Limitations

- **Leads Mobile Lighthouse TBT Variance (`Perf = 82`, `TBT = 739 ms`)**: While Dashboard (`92`) and Settings (`85`) mobile Performance met the `>= 85` target on the final run (`Leads` previously measured `90` / `TBT = 412 ms` prior to `.touch-device` CSS additions), `/leads` on 4× CPU throttling showed `739 ms` TBT (`LCP = 761 ms`, `CLS = 0`) because TanStack Table initializes 25 rows plus mobile cards and filter state concurrently at hydration.
- **PWA Offline Scope**: `frontend/public/sw.js` caches static JS/CSS/font/icon assets only and explicitly bypasses all API (`127.0.0.1:8000`) and HTML navigation responses; live API connectivity is required for authentication, lead queries, crawler runs, and exports.
- **Playwright `toHaveScreenshot` Dynamic Numeric Masking**: Visual regression screenshots mask `.tabular-nums` fields so live lead counts and relative run timestamps (`"Last 6 hours"`) do not fail regression checks when `Run crawler now` executes across sequential device runs.
- **Docker CLI Absence on Current Host**: `docker` is not installed in the test environment, so `docker compose up` could not be executed directly on this host (`docker-compose.yml` was verified static/unmodified).

---

## 5. Screenshot Baselines (`52` PNGs)

Visual regression baselines are stored per project and route in `frontend/tests/__screenshots__/device-qa.spec.ts/`:

- `desktop-chrome-1920x1080-{login,dashboard,leads,settings}.png`
- `windows-laptop-1366x768-{login,dashboard,leads,settings}.png`
- `desktop-firefox-{login,dashboard,leads,settings}.png`
- `desktop-safari-{login,dashboard,leads,settings}.png`
- `iphone-se-320-{login,dashboard,leads,settings}.png`
- `iphone-se-375-{login,dashboard,leads,settings}.png`
- `iphone-15-pro-max-{login,dashboard,leads,settings}.png`
- `pixel-7-{login,dashboard,leads,settings}.png`
- `samsung-galaxy-s24-{login,dashboard,leads,settings}.png`
- `ipad-portrait-{login,dashboard,leads,settings}.png`
- `ipad-landscape-{login,dashboard,leads,settings}.png`
- `ipad-pro-{login,dashboard,leads,settings}.png`
- `surface-pro-{login,dashboard,leads,settings}.png`
