import fs from "node:fs";
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type TestInfo } from "@playwright/test";

const ADMIN_EMAIL = process.env.QA_ADMIN_EMAIL || "admin@cloudcredit.io";
const ADMIN_PASSWORD = process.env.QA_ADMIN_PASSWORD || "LocalAdminDev!2026";

async function assertNoHorizontalOverflow(page: Page, routeLabel: string) {
  const dims = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    innerWidth: window.innerWidth,
  }));
  expect(
    dims.scrollWidth,
    `Horizontal overflow on ${routeLabel} (${dims.scrollWidth} > ${dims.innerWidth})`
  ).toBeLessThanOrEqual(dims.innerWidth);
}

async function assertTouchTargets(page: Page, routeLabel: string, hasTouch: boolean) {
  if (!hasTouch) return;
  const tooSmall = await page.evaluate(() => {
    const candidates = Array.from(
      document.querySelectorAll<HTMLElement>(
        [
          "button:not([data-tap-exempt])",
          '[role="button"]:not([data-tap-exempt])',
          '[role="switch"]',
          "select",
          'input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"])',
          "nav a[href]",
          "header a[href]",
          ".touch-target",
        ].join(",")
      )
    );
    const failures: Array<{ tag: string; label: string; width: number; height: number }> = [];
    for (const el of candidates) {
      const style = window.getComputedStyle(el);
      if (style.display === "none" || style.visibility === "hidden" || style.opacity === "0") {
        continue;
      }
      const rect = el.getBoundingClientRect();
      if (rect.width === 0 || rect.height === 0) continue;
      const w = Math.round(rect.width * 10) / 10;
      const h = Math.round(rect.height * 10) / 10;
      if (w < 43.5 || h < 43.5) {
        const label =
          el.getAttribute("aria-label") ||
          el.textContent?.trim().replace(/\s+/g, " ").slice(0, 40) ||
          el.id ||
          el.className;
        failures.push({ tag: el.tagName.toLowerCase(), label: String(label), width: w, height: h });
      }
    }
    return failures;
  });
  expect(
    tooSmall,
    `Touch targets under 44px on ${routeLabel}: ${JSON.stringify(tooSmall, null, 2)}`
  ).toEqual([]);
}

async function assertAxeClean(page: Page, label: string) {
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
    .analyze();
  const seriousOrCritical = results.violations.filter(
    (v) => v.impact === "serious" || v.impact === "critical"
  );
  expect(
    seriousOrCritical,
    `Axe serious/critical violations on ${label}: ${JSON.stringify(seriousOrCritical, null, 2)}`
  ).toEqual([]);
}

async function ensureTheme(page: Page, target: "Light" | "Dark") {
  const wantsDark = target === "Dark";
  const isCurrentlyDark = await page.evaluate(() =>
    document.documentElement.classList.contains("dark")
  );
  if (isCurrentlyDark === wantsDark) return;
  await page.getByRole("button", { name: "Toggle color theme" }).click();
  await page.getByRole("menuitem", { name: target }).click();
  await expect
    .poll(() => page.evaluate(() => document.documentElement.classList.contains("dark")))
    .toBe(wantsDark);
}

async function navigateViaAppNav(
  page: Page,
  viewportWidth: number,
  target: "Dashboard" | "Leads" | "Settings"
) {
  if (viewportWidth < 768) {
    const mobileNav = page.getByRole("navigation", { name: "Mobile bottom navigation" });
    await mobileNav.getByRole("link", { name: target }).click();
  } else {
    const desktopNav = page.getByRole("navigation", { name: "Primary navigation" });
    const linkName = target === "Settings" ? "Crawler Settings" : target;
    await desktopNav.getByRole("link", { name: linkName }).click();
  }
}

async function applyLeadsFilters(
  page: Page,
  viewportWidth: number,
  opts: {
    platform?: string;
    cloud?: string;
    keyword?: string;
    datePreset?: "Last 30 days";
  }
) {
  if (viewportWidth >= 1024) {
    if (opts.platform !== undefined) {
      await page.getByLabel("Filter by platform").selectOption(opts.platform);
    }
    if (opts.cloud !== undefined) {
      await page.getByLabel("Filter by cloud provider").selectOption(opts.cloud);
    }
    if (opts.keyword !== undefined) {
      await page.getByLabel("Filter by keyword").selectOption(opts.keyword);
    }
    if (opts.datePreset) {
      await page.getByRole("button", { name: "Filter by date range" }).click();
      await page.getByRole("button", { name: opts.datePreset }).click();
    }
  } else {
    await page.getByRole("button", { name: /^Filters/ }).click();
    if (opts.platform !== undefined) {
      await page.locator("#sheet-filter-platform").selectOption(opts.platform);
    }
    if (opts.cloud !== undefined) {
      await page.locator("#sheet-filter-cloud").selectOption(opts.cloud);
    }
    if (opts.keyword !== undefined) {
      await page.locator("#sheet-filter-keyword").selectOption(opts.keyword);
    }
    if (opts.datePreset) {
      await page.getByRole("button", { name: opts.datePreset }).click();
    }
    await page.getByRole("button", { name: "Apply filters" }).click();
  }
}

async function clearAllLeadsFilters(page: Page) {
  const clearChipBtn = page.getByRole("button", { name: "Clear all" });
  if (await clearChipBtn.isVisible().catch(() => false)) {
    await clearChipBtn.click();
    await expect(page).not.toHaveURL(/platform=|cloud_provider=|keyword=|date_from=/);
  }
}

test.describe("CloudCredit Device QA & Visual Suite", () => {
  test("full end-to-end flows, accessibility, responsiveness, and visual baselines", async ({
    page,
    hasTouch,
  }, testInfo: TestInfo) => {
    const viewport = page.viewportSize()!;
    const vw = viewport.width;
    const projectSlug = testInfo.project.name;

    // ------------------------------------------------------------------
    // 1a. Login Page (+ Light/Dark toggle check, Axe, Overflow, Baseline)
    // ------------------------------------------------------------------
    await page.goto("/login", { waitUntil: "networkidle" });
    await expect(page.getByRole("heading", { name: "CloudCredit Lead Intelligence" })).toBeVisible();

    // Ensure Light theme on login for deterministic baseline across OS/color-scheme
    const loginDark = await page.evaluate(() => document.documentElement.classList.contains("dark"));
    if (loginDark) {
      await page.getByRole("button", { name: "Toggle theme" }).click();
    }

    await assertNoHorizontalOverflow(page, `${projectSlug} /login`);
    await assertTouchTargets(page, `${projectSlug} /login`, hasTouch);
    await assertAxeClean(page, `${projectSlug} /login (light)`);
    await expect(page).toHaveScreenshot("login.png", { fullPage: true });

    await page.locator("#login-email").fill(ADMIN_EMAIL);
    await page.locator("#login-password").fill(ADMIN_PASSWORD);
    await page.getByRole("button", { name: "Sign in to Workspace" }).click();
    await page.waitForURL((url) => url.pathname === "/", { timeout: 20_000 });

    // ------------------------------------------------------------------
    // 2. Dashboard: KPI cards, charts, tables, overflow, Axe, Baseline
    // ------------------------------------------------------------------
    await expect(page.getByRole("heading", { name: "Lead Intelligence Dashboard" })).toBeVisible();
    await ensureTheme(page, "Light");

    for (const kpiTitle of [
      "Total Leads",
      "Hot Leads",
      "Warm Leads",
      "Cold Leads",
      "New Today",
      "Crawler Status",
    ]) {
      await expect(page.getByText(kpiTitle).first()).toBeVisible();
    }

    // Scroll into charts band so viewport-deferred Recharts charts mount cleanly on mobile too
    const chartsAnchor = page.getByText("Leads Discovered Over Time").first();
    await chartsAnchor.scrollIntoViewIfNeeded().catch(async () => {
      await page.evaluate(() => window.scrollTo(0, 950));
    });
    await expect(page.getByRole("heading", { name: "Leads Discovered Over Time" })).toBeVisible({
      timeout: 20_000,
    });
    await expect(page.getByRole("heading", { name: "Top Matched Keywords" })).toBeVisible({
      timeout: 20_000,
    });
    await expect
      .poll(() => page.locator(".recharts-responsive-container svg").count(), { timeout: 20_000 })
      .toBeGreaterThanOrEqual(5);

    await expect(page.getByRole("heading", { name: "Latest Hot Leads" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Recent Crawler Runs" })).toBeVisible();

    await page.evaluate(() => window.scrollTo(0, 0));
    await assertNoHorizontalOverflow(page, `${projectSlug} /`);
    await assertTouchTargets(page, `${projectSlug} /`, hasTouch);
    await assertAxeClean(page, `${projectSlug} / (light)`);
    await expect(page).toHaveScreenshot("dashboard.png", {
      fullPage: true,
      mask: [page.locator(".tabular-nums")],
    });

    // ------------------------------------------------------------------
    // 6. Navigation check (Drawer / Bottom Tabs / Collapsible Sidebar)
    // ------------------------------------------------------------------
    if (vw < 768) {
      await page.getByRole("button", { name: "Open navigation menu" }).click();
      await expect(page.getByRole("navigation", { name: "Mobile drawer navigation" })).toBeVisible();
      await page.getByRole("button", { name: "Close panel" }).click();
      await expect(
        page.getByRole("navigation", { name: "Mobile drawer navigation" })
      ).toBeHidden();
    } else if (vw >= 1024) {
      await page.getByRole("button", { name: "Collapse sidebar" }).click();
      await expect(page.getByRole("button", { name: "Expand sidebar" })).toBeVisible();
      await page.getByRole("button", { name: "Expand sidebar" }).click();
    } else {
      await page.getByRole("button", { name: "Expand tablet sidebar" }).click();
      await expect(page.getByRole("button", { name: "Collapse tablet sidebar" })).toBeVisible();
      await page.getByRole("button", { name: "Collapse tablet sidebar" }).click();
    }

    await navigateViaAppNav(page, vw, "Leads");
    await page.waitForURL((url) => url.pathname === "/leads", { timeout: 15_000 });
    await expect(page.getByRole("heading", { name: "Discovered Leads" })).toBeVisible();

    // Wait for first lead card or table row
    const mobileLeadBtn = page.locator("article button.w-full").first();
    const desktopLeadRow = page.locator("tbody tr").first();
    await expect(vw < 768 ? mobileLeadBtn : desktopLeadRow).toBeVisible({ timeout: 20_000 });

    await assertNoHorizontalOverflow(page, `${projectSlug} /leads`);
    await assertTouchTargets(page, `${projectSlug} /leads`, hasTouch);
    await assertAxeClean(page, `${projectSlug} /leads (light)`);
    await expect(page).toHaveScreenshot("leads.png", {
      fullPage: true,
      mask: [page.locator(".tabular-nums")],
    });

    // ------------------------------------------------------------------
    // 3. Leads Filters: platform, cloud, keyword, date range alone & combined
    // ------------------------------------------------------------------
    await applyLeadsFilters(page, vw, { platform: "REDDIT" });
    await expect(page).toHaveURL(/platform=REDDIT/);
    await clearAllLeadsFilters(page);

    await applyLeadsFilters(page, vw, { cloud: "AWS" });
    await expect(page).toHaveURL(/cloud_provider=AWS/);
    await clearAllLeadsFilters(page);

    // Pick first concrete keyword option cleanly regardless of viewport
    let sampleKeyword = "AWS credits";
    if (vw >= 1024) {
      const kwOpts = await page.getByLabel("Filter by keyword").locator("option").all();
      if (kwOpts.length > 1) sampleKeyword = (await kwOpts[1].getAttribute("value")) || sampleKeyword;
    } else {
      await page.getByRole("button", { name: /^Filters/ }).click();
      const kwOpts = await page.locator("#sheet-filter-keyword option").all();
      if (kwOpts.length > 1) sampleKeyword = (await kwOpts[1].getAttribute("value")) || sampleKeyword;
      await page.getByRole("button", { name: "Close filters" }).click();
    }

    await applyLeadsFilters(page, vw, { keyword: sampleKeyword });
    await expect(page).toHaveURL(/keyword=/);
    await clearAllLeadsFilters(page);

    await applyLeadsFilters(page, vw, { datePreset: "Last 30 days" });
    await expect(page).toHaveURL(/date_from=.*&date_to=|date_to=.*&date_from=/);
    await clearAllLeadsFilters(page);

    // Combined filter check
    await applyLeadsFilters(page, vw, {
      platform: "REDDIT",
      cloud: "AWS",
      datePreset: "Last 30 days",
    });
    await expect(page).toHaveURL(/platform=REDDIT/);
    await expect(page).toHaveURL(/cloud_provider=AWS/);
    await expect(page).toHaveURL(/date_from=/);

    // ------------------------------------------------------------------
    // 4. Export CSV and Excel with filters applied
    // ------------------------------------------------------------------
    const triggerExport = async (fmt: "csv" | "xlsx") => {
      const downloadPromise = page.waitForEvent("download", { timeout: 25_000 });
      await page.getByRole("button", { name: "Choose export format" }).click();
      await page
        .getByRole("menuitem", { name: fmt === "csv" ? /Export CSV/i : /Export Excel/i })
        .click();
      const download = await downloadPromise;
      expect(download.suggestedFilename().toLowerCase()).toContain(`.${fmt}`);
      const dlPath = await download.path();
      if (dlPath) {
        const stat = fs.statSync(dlPath);
        expect(stat.size).toBeGreaterThan(20);
      }
    };

    await triggerExport("csv");
    await triggerExport("xlsx");
    await clearAllLeadsFilters(page);

    // ------------------------------------------------------------------
    // 3b. Open Lead Detail Drawer -> Change Status -> Save Notes -> Restore
    // ------------------------------------------------------------------
    if (vw < 768) {
      await mobileLeadBtn.click();
    } else {
      await desktopLeadRow.locator("td").nth(1).click();
    }

    const statusSelect = page.locator("#drawer-lead-status");
    const notesTextarea = page.locator("#drawer-lead-notes");
    await expect(statusSelect).toBeVisible({ timeout: 10_000 });
    await assertTouchTargets(page, `${projectSlug} lead detail drawer`, hasTouch);

    const origStatus = await statusSelect.inputValue();
    const origNotes = await notesTextarea.inputValue();
    const nextStatus = origStatus === "QUALIFIED" ? "CONTACTED" : "QUALIFIED";
    const qaNotes = `${origNotes ? `${origNotes} ` : ""}[QA-${projectSlug}]`;

    await statusSelect.selectOption(nextStatus);
    await notesTextarea.fill(qaNotes);
    await page.getByRole("button", { name: "Save changes" }).click();
    await expect(page.getByText("Lead updated").first()).toBeVisible({ timeout: 15_000 });

    // Restore original lead status & notes so workspace state stays pristine
    await statusSelect.selectOption(origStatus);
    await notesTextarea.fill(origNotes);
    await page.getByRole("button", { name: "Save changes" }).click();
    await expect(page.getByText("Lead updated").first()).toBeVisible({ timeout: 15_000 });
    await page.getByRole("button", { name: "Close", exact: true }).click();
    await expect(statusSelect).toBeHidden();

    // ------------------------------------------------------------------
    // 5. Crawler Settings: Keyword CRUD, Frequency, Run Crawler, Run History
    // ------------------------------------------------------------------
    await navigateViaAppNav(page, vw, "Settings");
    await page.waitForURL((url) => url.pathname === "/settings", { timeout: 15_000 });
    await expect(page.getByRole("heading", { name: "Crawler Settings" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Crawler Run History" })).toBeVisible({
      timeout: 20_000,
    });

    await assertNoHorizontalOverflow(page, `${projectSlug} /settings`);
    await assertTouchTargets(page, `${projectSlug} /settings`, hasTouch);
    await assertAxeClean(page, `${projectSlug} /settings (light)`);
    await expect(page).toHaveScreenshot("settings.png", {
      fullPage: true,
      mask: [page.locator(".tabular-nums")],
    });

    const uniqueKw = `qa-cloud-${projectSlug.slice(0, 12)}-${Date.now().toString(36)}`;
    const editedKw = `${uniqueKw}-v2`;

    // Add keyword
    if (vw < 768) {
      await page.getByRole("button", { name: "Add keyword" }).click();
      await page.locator("#mobile-new-keyword-term").fill(uniqueKw);
      await page.locator("#mobile-new-keyword-cloud").selectOption("AWS");
      await page.getByRole("dialog").getByRole("button", { name: "Add Keyword", exact: true }).click();
    } else {
      await page.locator("#new-keyword-term").fill(uniqueKw);
      await page.locator("#new-keyword-cloud").selectOption("AWS");
      await page.getByRole("button", { name: "Add Keyword" }).click();
    }
    await expect(page.getByText(uniqueKw, { exact: true }).locator("visible=true")).toBeVisible({
      timeout: 15_000,
    });

    // Edit keyword
    if (vw < 768) {
      await page.getByRole("button", { name: `Actions for ${uniqueKw}` }).click();
      await page.getByRole("menuitem", { name: "Edit keyword" }).click();
      await page.getByLabel("Edit keyword term").locator("visible=true").fill(editedKw);
      await page.getByRole("button", { name: "Save", exact: true }).click();
    } else {
      await page.getByRole("button", { name: `Edit ${uniqueKw}` }).click();
      await page.getByLabel("Edit keyword term").locator("visible=true").fill(editedKw);
      await page.getByRole("button", { name: "Save keyword edits" }).click();
    }
    await expect(page.getByText(editedKw, { exact: true }).locator("visible=true")).toBeVisible({
      timeout: 15_000,
    });

    // Disable keyword
    const kwSwitch = page
      .getByRole("switch", { name: `Toggle ${editedKw}` })
      .locator("visible=true");
    await kwSwitch.click();
    await expect(kwSwitch).toHaveAttribute("aria-checked", "false");

    // Delete keyword + confirm
    if (vw < 768) {
      await page.getByRole("button", { name: `Actions for ${editedKw}` }).click();
      await page.getByRole("menuitem", { name: "Delete keyword" }).click();
    } else {
      await page.getByRole("button", { name: `Delete ${editedKw}` }).click();
    }
    await page.getByRole("button", { name: "Delete keyword", exact: true }).click();
    await expect(page.getByText(editedKw, { exact: true })).toHaveCount(0, { timeout: 15_000 });

    // Change frequency + save + restore
    const freqGroup = page.locator("#crawl-frequency-select");
    const checkedFreq = freqGroup.locator('[role="radio"][aria-checked="true"]');
    const origFreqName = (await checkedFreq.getAttribute("aria-label")) || "Every 12h";
    const targetFreqName = origFreqName === "Every 12h" ? "Every 24h" : "Every 12h";
    const visibleSaveBtn = page.locator('button:visible:has-text("Save settings")').first();

    await freqGroup.getByRole("radio", { name: targetFreqName }).click();
    await visibleSaveBtn.click();
    await expect(page.getByText("Crawler settings saved").first()).toBeVisible({ timeout: 15_000 });

    await freqGroup.getByRole("radio", { name: origFreqName }).click();
    await visibleSaveBtn.click();
    await expect(page.getByText("Crawler settings saved").first()).toBeVisible({ timeout: 15_000 });

    // Run crawler + verify run history updates cleanly
    await page.getByRole("button", { name: "Run crawler now" }).click();
    await expect(page.getByText("Crawler run finished").first()).toBeVisible({ timeout: 35_000 });
    await expect(page.getByRole("heading", { name: "Crawler Run History" })).toBeVisible();

    // ------------------------------------------------------------------
    // 7. Dark Mode + Axe Accessibility Scan on Dark Theme
    // ------------------------------------------------------------------
    await ensureTheme(page, "Dark");
    await assertNoHorizontalOverflow(page, `${projectSlug} /settings (dark)`);
    await assertAxeClean(page, `${projectSlug} /settings (dark)`);

    // Check dark theme also persists across Dashboard
    await navigateViaAppNav(page, vw, "Dashboard");
    await page.waitForURL((url) => url.pathname === "/", { timeout: 15_000 });
    await expect
      .poll(() => page.evaluate(() => document.documentElement.classList.contains("dark")))
      .toBe(true);
    await assertAxeClean(page, `${projectSlug} / (dark)`);
    await ensureTheme(page, "Light");

    // ------------------------------------------------------------------
    // 1b. Logout Flow
    // ------------------------------------------------------------------
    await page.getByRole("button", { name: /User menu/i }).click();
    await page.getByRole("menuitem", { name: "Log out" }).click();
    await page.waitForURL((url) => url.pathname === "/login", { timeout: 15_000 });
    await expect(page.getByRole("button", { name: "Sign in to Workspace" })).toBeVisible();
  });
});
