// Expanded accessibility, responsive, keyboard, RTL/LTR and reduced-motion checks.
// Uses playwright-core with a locally installed Chromium-based browser and axe-core
// WCAG 2.0/2.1/2.2 A+AA tags. Covers public, management, and owner/admin routes.
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import axe from "axe-core";
import { chromium } from "playwright-core";

const args = process.argv.slice(2);
function argValue(name, fallback) {
  const index = args.indexOf(name);
  return index >= 0 && args[index + 1] ? args[index + 1] : fallback;
}

const baseUrl = argValue("--base-url", "http://127.0.0.1:8010").replace(/\/$/, "");
const outDir = argValue(
  "--out-dir",
  join(process.cwd(), "docs", "reports", "artifacts", "a6-acceptance", "a11y-final"),
);
const forwardedProto = argValue("--forwarded-proto", "");
const seedFile = argValue("--seed-file", "");
const adminEmail = argValue("--admin-email", "owner@example.com");
const adminPassword = argValue("--admin-password", "OwnerStrongPass!2026");
const pathArg = argValue("--paths", "");
const publicPaths = (pathArg ||
  [
    "/fa/",
    "/en/",
    "/fa/catalog/",
    "/en/catalog/",
    "/fa/cart/",
    "/fa/account/login/",
    "/fa/species/",
    "/en/species/",
    "/fa/species/a6-neocaridina-fa/",
    "/en/species/a6-neocaridina-en/",
    "/fa/knowledge/",
    "/en/knowledge/",
    "/fa/knowledge/a6-water-guide/",
    "/en/knowledge/a6-water-guide-en/",
    "/fa/compatibility/",
    "/en/compatibility/",
    "/fa/assistant/",
    "/en/assistant/",
  ].join(","))
  .split(",")
  .map((item) => item.trim())
  .filter(Boolean);
let seed = null;
if (seedFile && existsSync(seedFile)) {
  seed = JSON.parse(readFileSync(seedFile, "utf-8"));
}
const adminPaths = (
  argValue(
    "--admin-paths",
    [
      "/fa/manage/species/",
      ...(seed?.species_ids?.[0] ? [`/fa/manage/species/${seed.species_ids[0]}/`] : []),
      "/fa/manage/knowledge/",
      ...(seed?.article_ids?.[0] ? [`/fa/manage/knowledge/${seed.article_ids[0]}/`] : []),
      "/fa/manage/compatibility/",
      "/fa/manage/ai/",
      "/fa/growth/",
      "/fa/aquariums/",
      "/fa/aquariums/new/",
      "/operations/status/",
      "/admin/",
    ].join(","),
  )
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean)
);
const viewports = argValue("--viewports", "320,360,375,390,430,768,1024,1280,1440")
  .split(",")
  .map((item) => Number.parseInt(item.trim(), 10))
  .filter((value) => Number.isFinite(value) && value > 0);
const screenshotWidths = new Set([320, 390, 768, 1440]);

const executableCandidates = [
  process.env.BROWSER_EXECUTABLE,
  chromium.executablePath(),
  "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
  "C:/Program Files/Microsoft/Edge/Application/msedge.exe",
  "C:/Program Files/Google/Chrome/Application/chrome.exe",
  "/usr/bin/google-chrome",
  "/usr/bin/chromium",
  "/usr/bin/chromium-browser",
].filter(Boolean);
const executablePath = executableCandidates.find((candidate) => existsSync(candidate));
if (!executablePath) {
  console.error("No Chromium-based browser executable found. Set BROWSER_EXECUTABLE.");
  process.exit(1);
}
mkdirSync(outDir, { recursive: true });
const failures = [];
const results = [];
const scenarios = {
  menus: [],
  dialogs: [],
  formErrors: [],
  reducedMotion: [],
  assistantConversation: [],
  compatibilityResult: [],
  aquariumPlan: [],
  knowledgeReview: [],
  seoGrowth: [],
};

function fail(message) {
  failures.push(message);
}
function attachDiagnostics(page) {
  const d = { consoleErrors: [], pageErrors: [], failedRequests: [], badResponses: [] };
  page.on("console", (m) => {
    if (m.type() !== "error") return;
    const loc = m.location().url || "unknown";
    if (!loc.endsWith("/favicon.ico")) d.consoleErrors.push(`${m.text()} [${loc}]`);
  });
  page.on("pageerror", (e) => d.pageErrors.push(String(e)));
  page.on("requestfailed", (r) => {
    if (!r.url().endsWith("/favicon.ico")) d.failedRequests.push(`${r.url()} (${r.failure()?.errorText || "failed"})`);
  });
  page.on("response", (r) => {
    if (r.status() >= 400 && !r.url().endsWith("/favicon.ico")) d.badResponses.push(`${r.status()} ${r.url()}`);
  });
  return d;
}
async function clickWait(page, locator) {
  const [response] = await Promise.all([
    page.waitForNavigation({ waitUntil: "domcontentloaded", timeout: 15000 }).catch(() => null),
    locator.click(),
  ]);
  // Let late subresources (for example the SVG favicon) finish before the next
  // navigation. Otherwise the browser aborts them and reports net::ERR_ABORTED
  // for the following route, which is a navigation lifecycle race, not a page bug.
  await page.waitForLoadState("networkidle").catch(() => null);
  return response;
}
async function login(page, email = adminEmail, password = adminPassword) {
  await page.goto(`${baseUrl}/fa/account/login/?next=/fa/`, { waitUntil: "domcontentloaded" });
  await page.fill('input[name="email"]', email);
  await page.fill('input[name="password"]', password);
  await Promise.all([
    page.waitForLoadState("domcontentloaded"),
    page.locator('form:has(input[name="email"]) button[type="submit"]').first().click(),
  ]);
  await page.waitForLoadState("networkidle").catch(() => null);
  return !page.url().includes("/account/login/");
}
async function runAxe(page) {
  return await page.evaluate(async () => {
    const run = await window.axe.run(document, {
      runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"] },
    });
    return {
      violations: run.violations.map((item) => ({
        id: item.id,
        impact: item.impact,
        help: item.help,
        nodes: item.nodes.map((node) => ({ target: node.target, failureSummary: node.failureSummary })),
      })),
      passes: run.passes.length,
      incomplete: run.incomplete.length,
    };
  });
}
async function structure(page) {
  return await page.evaluate(() => {
    const visible = (el) => {
      const s = getComputedStyle(el);
      const r = el.getBoundingClientRect();
      return s.display !== "none" && s.visibility !== "hidden" && r.width > 0 && r.height > 0;
    };
    const name = (el) => {
      if (el.getAttribute("aria-label")) return el.getAttribute("aria-label").trim();
      const by = el.getAttribute("aria-labelledby");
      if (by) {
        const text = by.split(/\s+/).map((id) => document.getElementById(id)?.textContent?.trim() || "").join(" ").trim();
        if (text) return text;
      }
      if (el.id) {
        const label = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
        if (label?.textContent?.trim()) return label.textContent.trim();
      }
      if (el.closest("label")?.textContent?.trim()) return el.closest("label").textContent.trim();
      return el.getAttribute("title")?.trim() || "";
    };
    const unlabeled = [];
    for (const el of document.querySelectorAll("input, select, textarea")) {
      const type = (el.getAttribute("type") || "").toLowerCase();
      if (["hidden", "submit", "button", "reset", "image"].includes(type)) continue;
      if (!visible(el)) continue;
      if (!name(el)) unlabeled.push({ tag: el.tagName.toLowerCase(), type, name: el.getAttribute("name") || "", id: el.id || "" });
    }
    const clip = [];
    for (const el of document.querySelectorAll("main *")) {
      if (!visible(el)) continue;
      if (el.clientHeight <= 1 || el.classList.contains("visually-hidden") || el.classList.contains("sr-only")) continue;
      const s = getComputedStyle(el);
      if (["auto", "scroll", "hidden", "clip"].includes(s.overflowX) && el.scrollWidth > el.clientWidth + 1 && el.clientWidth > 0) {
        clip.push({ tag: el.tagName.toLowerCase(), className: String(el.className || "").slice(0, 60), scrollWidth: el.scrollWidth, clientWidth: el.clientWidth });
      }
    }
    return {
      unlabeled,
      clipped: clip.slice(0, 5),
      h1Count: document.querySelectorAll("h1").length,
      mainCount: document.querySelectorAll("main").length,
      hasSkipLink: Boolean(document.querySelector("a.skip-link")),
      unlabeledNavs: [...document.querySelectorAll("nav")].filter((n) => !(n.getAttribute("aria-label") || n.getAttribute("aria-labelledby"))).length,
      overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
      direction: document.documentElement.dir || getComputedStyle(document.documentElement).direction,
      lang: document.documentElement.lang,
    };
  });
}
async function auditPage(page, path, label, category, options = {}) {
  const before = { ...options.diagnostics } || {};
  // Wait for network idle so the favicon fetch completes before diagnostics are
  // read or the next route navigation cancels it (net::ERR_ABORTED).
  const response = await page.goto(`${baseUrl}${path}`, { waitUntil: "networkidle" });
  const status = response?.status() ?? 0;
  await page.waitForFunction(() => Boolean(window.axe), null, { timeout: 5000 }).catch(() => null);
  if (status !== 200) fail(`${label}: expected 200, got ${status}`);
  const axeResult = await runAxe(page);
  const serious = axeResult.violations.filter((item) => item.impact === "critical" || item.impact === "serious");
  if (serious.length > 0) fail(`${label}: ${serious.map((item) => item.id).join(", ")}`);
  const s = await structure(page);
  if (s.overflow > 1) fail(`${label}: horizontal overflow ${s.overflow}px`);
  if (s.clipped.length > 0) fail(`${label}: clipped content ${JSON.stringify(s.clipped)}`);
  if (s.h1Count !== 1) fail(`${label}: expected one h1, got ${s.h1Count}`);
  if (category === "public" && s.mainCount < 1) fail(`${label}: main landmark missing`);
  if (category === "public" && !s.hasSkipLink) fail(`${label}: skip link missing`);
  if (s.unlabeled.length > 0) fail(`${label}: unlabeled controls ${JSON.stringify(s.unlabeled.slice(0, 3))}`);
  if (s.unlabeledNavs > 0) fail(`${label}: ${s.unlabeledNavs} nav landmarks without labels`);
  if (path.startsWith("/fa/") && s.direction !== "rtl") fail(`${label}: Persian expected rtl, got ${s.direction}`);
  if (path.startsWith("/en/") && s.direction !== "ltr") fail(`${label}: English expected ltr, got ${s.direction}`);
  if (path.startsWith("/fa/") && s.lang !== "fa") fail(`${label}: expected lang fa, got ${s.lang}`);
  if (path.startsWith("/en/") && s.lang !== "en") fail(`${label}: expected lang en, got ${s.lang}`);
  const d = options.diagnostics;
  if (d) {
    const nc = d.consoleErrors.slice(before.console ?? 0);
    const np = d.pageErrors.slice(before.page ?? 0);
    const nf = d.failedRequests.slice(before.request ?? 0);
    const nb = d.badResponses.slice(before.response ?? 0);
    if (nc.length) fail(`${label}: console errors ${nc.join(" | ")}`);
    if (np.length) fail(`${label}: page errors ${np.join(" | ")}`);
    if (nf.length) fail(`${label}: failed requests ${nf.join(" | ")}`);
    if (nb.length) fail(`${label}: HTTP errors ${nb.join(" | ")}`);
  }
  let screenshot = "";
  const width = page.viewportSize()?.width ?? 0;
  if (options.screenshot || screenshotWidths.has(width)) {
    const slug = label.replace(/[^a-zA-Z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 100);
    screenshot = join(outDir, `${slug}.png`);
    await page.screenshot({ path: screenshot, fullPage: false });
  }
  const entry = {
    path,
    label,
    category,
    width: page.viewportSize()?.width,
    status,
    axeViolationCount: axeResult.violations.length,
    seriousViolationCount: serious.length,
    violations: axeResult.violations,
    passes: axeResult.passes,
    incomplete: axeResult.incomplete,
    overflow: s.overflow,
    direction: s.direction,
    lang: s.lang,
    h1Count: s.h1Count,
    mainCount: s.mainCount,
    hasSkipLink: s.hasSkipLink,
    unlabeledControlCount: s.unlabeled.length,
    clippedCount: s.clipped.length,
    screenshot,
  };
  results.push(entry);
  return entry;
}
async function keyboardCheck(page, path, label) {
  await page.evaluate(() => window.scrollTo(0, 0));
  const seq = [];
  for (let i = 0; i < 6; i += 1) {
    await page.keyboard.press("Tab");
    const info = await page.evaluate(() => {
      const el = document.activeElement;
      if (!el || el === document.body) return null;
      const st = getComputedStyle(el);
      const r = el.getBoundingClientRect();
      return {
        tag: el.tagName.toLowerCase(),
        id: el.id || "",
        className: typeof el.className === "string" ? el.className : "",
        indicator: (st.outlineStyle !== "none" && parseFloat(st.outlineWidth || "0") > 0) || (st.boxShadow && st.boxShadow !== "none"),
        visible: r.width > 0 && r.height > 0,
      };
    });
    if (!info) break;
    seq.push(info);
  }
  const distinct = new Set(seq.map((x) => `${x.tag}#${x.id}.${x.className}`)).size;
  const expectSkip = !path.startsWith("/admin") && !path.startsWith("/operations/");
  if (expectSkip && !(seq[0]?.className || "").includes("skip-link")) fail(`${label}: first Tab did not focus skip link`);
  if (distinct < 2) fail(`${label}: keyboard reached fewer than 2 distinct elements`);
  if (!seq[0]?.indicator) fail(`${label}: focused element lacks visible focus indicator`);
  return { label, path, distinct, skipLink: (seq[0]?.className || "").includes("skip-link"), firstIndicator: seq[0]?.indicator ?? false };
}

const browser = await chromium.launch({ executablePath, headless: true });
const browserVersion = browser.version();
try {
  // Menus and dialogs.
  for (const width of [390, 1440]) {
    for (const lang of ["fa", "en"]) {
      const ctx = await browser.newContext({ viewport: { width, height: 900 } });
      const page = await ctx.newPage();
      await page.goto(`${baseUrl}/${lang}/`, { waitUntil: "networkidle" });
      const summary = page.locator("details.nav-menu summary").first();
      await summary.focus();
      await page.keyboard.press("Enter");
      const opened = await page.locator("details.nav-menu").first().evaluate((el) => el.open);
      const navVisible = await page.locator("details.nav-menu nav a").first().isVisible().catch(() => false);
      await page.keyboard.press("Enter");
      const closed = await page.locator("details.nav-menu").first().evaluate((el) => !el.open);
      scenarios.menus.push({ width, lang, opened, navVisible, closed });
      if (!opened || !navVisible || !closed) fail(`menu ${lang}@${width}: keyboard toggle failed`);
      const dialogs = await page.evaluate(() =>
        [...document.querySelectorAll('dialog[open], [role="dialog"], [aria-modal="true"]')].map((el) => ({
          tag: el.tagName.toLowerCase(),
          label: el.getAttribute("aria-label") || el.getAttribute("aria-labelledby") || el.textContent?.trim().slice(0, 60) || "",
        })),
      );
      scenarios.dialogs.push({ width, lang, count: dialogs.length, dialogs });
      for (const dlg of dialogs) if (!dlg.label) fail(`dialog ${lang}@${width}: dialog has no accessible name`);
      await ctx.close();
    }
  }

  // Form validation error states (labels + role=alert).
  for (const lang of ["fa", "en"]) {
    const ctx = await browser.newContext({ viewport: { width: 390, height: 900 } });
    const page = await ctx.newPage();
    const d = attachDiagnostics(page);
    await page.goto(`${baseUrl}/${lang}/account/login/`, { waitUntil: "networkidle" });
    await page.fill('input[name="email"]', "invalid-user@example.test");
    await page.fill('input[name="password"]', "WrongPassword!123");
    await Promise.all([
      page.waitForLoadState("domcontentloaded"),
      page.locator('form button[type="submit"]').first().click(),
    ]);
    const count = await page.locator(".form-error").count();
    const role = await page.locator(".form-error").first().getAttribute("role").catch(() => "");
    const visible = await page.locator(".form-error").first().isVisible().catch(() => false);
    const shot = join(outDir, `form-error-login-${lang}-390.png`);
    await page.screenshot({ path: shot, fullPage: false });
    scenarios.formErrors.push({ lang, count, role, visible, screenshot: shot });
    if (count < 1 || !visible) fail(`form error ${lang}: invalid login did not show visible error`);
    if (role !== "alert") fail(`form error ${lang}: error role is ${role || "missing"}`);
    if (d.failedRequests.length || d.pageErrors.length) fail(`form error ${lang}: request/page errors`);
    await ctx.close();
  }

  // Public + authenticated admin matrix across all required widths.
  for (const width of viewports) {
    const ctx = await browser.newContext({
      viewport: { width, height: 900 },
      colorScheme: "light",
      reducedMotion: "no-preference",
      extraHTTPHeaders: forwardedProto ? { "X-Forwarded-Proto": forwardedProto } : {},
      ignoreHTTPSErrors: true,
    });
    await ctx.addInitScript({ content: axe.source });
    const page = await ctx.newPage();
    const d = attachDiagnostics(page);
    let loggedIn = false;
    for (const path of [...publicPaths, ...adminPaths]) {
      const isAdmin = adminPaths.includes(path);
      const label = `${isAdmin ? "admin" : "public"}:${path}@${width}`;
      if (isAdmin && !loggedIn) {
        loggedIn = await login(page);
        if (!loggedIn) {
          fail(`${label}: admin login failed`);
          break;
        }
        d.consoleErrors.length = 0;
        d.pageErrors.length = 0;
        d.failedRequests.length = 0;
        d.badResponses.length = 0;
      }
      const before = {
        console: d.consoleErrors.length,
        page: d.pageErrors.length,
        request: d.failedRequests.length,
        response: d.badResponses.length,
      };
      try {
        await auditPage(page, path, label, isAdmin ? "admin" : "public", { diagnostics: d });
        if (["/fa/", "/en/", "/fa/catalog/", "/fa/account/login/", "/fa/species/", "/fa/compatibility/", "/fa/manage/species/", "/admin/"].includes(path)) {
          const kb = await keyboardCheck(page, path, label);
          scenarios.menus.push({ kind: "keyboard", ...kb });
          await page.goto(`${baseUrl}${path}`, { waitUntil: "networkidle" });
        }
      } catch (error) {
        fail(`${label}: ${String(error?.message || error)}`);
      }
    }
    await ctx.close();
  }

  // Reduced motion checks.
  for (const width of [390, 1440]) {
    for (const path of ["/fa/species/", "/en/assistant/"]) {
      const ctx = await browser.newContext({ viewport: { width, height: 900 }, reducedMotion: "reduce" });
      const page = await ctx.newPage();
      try {
        const response = await page.goto(`${baseUrl}${path}`, { waitUntil: "networkidle" });
        const info = await page.evaluate(() => {
          let maxDuration = 0;
          for (const el of document.querySelectorAll("*")) {
            const st = getComputedStyle(el);
            for (const value of [st.animationDuration, st.transitionDuration, st.animationDelay, st.transitionDelay]) {
              for (const part of String(value).split(",")) {
                const seconds = parseFloat(part);
                if (Number.isFinite(seconds) && seconds > maxDuration) maxDuration = seconds;
              }
            }
          }
          return { matches: matchMedia("(prefers-reduced-motion: reduce)").matches, maxDuration };
        });
        scenarios.reducedMotion.push({ path, width, status: response?.status(), ...info });
        if (response?.status() !== 200) fail(`reduced motion ${path}@${width}: status ${response?.status()}`);
        if (!info.matches) fail(`reduced motion ${path}@${width}: media query inactive`);
        if (info.maxDuration > 0.01) fail(`reduced motion ${path}@${width}: duration ${info.maxDuration}s`);
      } catch (error) {
        fail(`reduced motion ${path}@${width}: ${String(error?.message || error)}`);
      } finally {
        await ctx.close();
      }
    }
  }

  // Interactive scenarios at mobile and desktop widths (fresh authenticated context each).
  for (const width of [390, 1440]) {
    const ctx = await browser.newContext({ viewport: { width, height: 900 }, colorScheme: "light" });
    await ctx.addInitScript({ content: axe.source });
    const page = await ctx.newPage();
    const d = attachDiagnostics(page);
    try {
      if (!(await login(page))) fail(`scenario login @${width} failed`);
      d.consoleErrors.length = 0;
      d.pageErrors.length = 0;
      d.failedRequests.length = 0;
      d.badResponses.length = 0;

      // Compatibility result scenario.
      await page.goto(`${baseUrl}/fa/compatibility/`, { waitUntil: "networkidle" });
      await page.waitForFunction(() => Boolean(window.axe), null, { timeout: 5000 }).catch(() => null);
      const boxes = page.locator('input[name="species_id"]');
      if ((await boxes.count()) >= 2) {
        await boxes.nth(0).check();
        await boxes.nth(1).check();
        await page.fill("#compat-volume", "60");
        await page.fill("#compat-temp", "22");
        await clickWait(page, page.locator('form:has(#compat-volume) button[type="submit"]'));
        const beforeC = { console: d.consoleErrors.length, page: d.pageErrors.length, request: d.failedRequests.length, response: d.badResponses.length };
        const axeResult = await runAxe(page);
        const serious = axeResult.violations.filter((i) => i.impact === "critical" || i.impact === "serious");
        const s = await structure(page);
        if (serious.length) fail(`compatibility result @${width}: ${serious.map((i) => i.id).join(", ")}`);
        if (s.overflow > 1) fail(`compatibility result @${width}: overflow ${s.overflow}`);
        if (s.unlabeled.length) fail(`compatibility result @${width}: unlabeled controls`);
        const shot = join(outDir, `compatibility-result-${width}.png`);
        await page.screenshot({ path: shot, fullPage: false });
        scenarios.compatibilityResult.push({ width, status: page.url(), serious: serious.length, overflow: s.overflow, h1Count: s.h1Count, screenshot: shot });
        if (d.consoleErrors.length > beforeC.console || d.pageErrors.length > beforeC.page || d.failedRequests.length > beforeC.request) {
          fail(`compatibility result @${width}: browser errors`);
        }
      } else {
        fail(`compatibility result @${width}: fewer than two species checkboxes`);
      }

      // Guest assistant conversation scenario.
      await page.goto(`${baseUrl}/fa/assistant/`, { waitUntil: "networkidle" });
      await page.selectOption("#assistant-workflow", "aquatic_expert");
      await clickWait(page, page.locator('form:has(input[name="action"][value="start"]) button[type="submit"]'));
      await page.fill('textarea[name="message"]', "دمای مناسب میگو چیست؟");
      await clickWait(page, page.locator('form:has(input[name="action"][value="send"]) button[type="submit"]'));
      {
        const axeResult = await runAxe(page);
        const serious = axeResult.violations.filter((i) => i.impact === "critical" || i.impact === "serious");
        const s = await structure(page);
        if (serious.length) fail(`assistant conversation @${width}: ${serious.map((i) => i.id).join(", ")}`);
        if (s.overflow > 1) fail(`assistant conversation @${width}: overflow ${s.overflow}`);
        if (s.unlabeled.length) fail(`assistant conversation @${width}: unlabeled controls`);
        const shot = join(outDir, `assistant-conversation-${width}.png`);
        await page.screenshot({ path: shot, fullPage: false });
        scenarios.assistantConversation.push({ width, serious: serious.length, overflow: s.overflow, h1Count: s.h1Count, screenshot: shot });
      }

      // Aquarium planner + saved plan snapshot scenario.
      await page.goto(`${baseUrl}/fa/aquariums/new/`, { waitUntil: "networkidle" });
      await page.fill("#aq-name", `A11y Tank ${width}`);
      await page.fill("#aq-length", "60");
      await page.fill("#aq-width", "30");
      await page.fill("#aq-height", "30");
      await page.fill("#aq-temp", "23");
      await page.fill("#aq-substrate", "Sand");
      await clickWait(page, page.locator('form:has(#aq-name) button[type="submit"]'));
      const aqUrl = page.url();
      const addSpecies = page.locator('form:has(input[name="action"][value="add_species"])');
      if ((await addSpecies.count()) === 1 && seed?.species_ids?.[0]) {
        await addSpecies.locator('select[name="species_id"]').selectOption(seed.species_ids[0]);
        await addSpecies.locator('input[name="count"]').fill("2");
        await clickWait(page, addSpecies.locator('button[type="submit"]'));
      }
      const param = page.locator('form:has(input[name="action"][value="add_parameter"])');
      if ((await param.count()) === 1) {
        await param.locator('input[name="temperature_c"]').fill("23");
        await param.locator('input[name="ph"]').fill("7.2");
        await clickWait(page, param.locator('button[type="submit"]'));
      }
      const evalForm = page.locator('form:has(input[name="action"][value="evaluate"])');
      if ((await evalForm.count()) === 1) await clickWait(page, evalForm.locator('button[type="submit"]'));
      const saveForm = page.locator('form:has(input[name="action"][value="save_plan"])');
      if ((await saveForm.count()) === 1) await clickWait(page, saveForm.locator('button[type="submit"]'));
      {
        const axeResult = await runAxe(page);
        const serious = axeResult.violations.filter((i) => i.impact === "critical" || i.impact === "serious");
        const s = await structure(page);
        if (serious.length) fail(`aquarium plan @${width}: ${serious.map((i) => i.id).join(", ")}`);
        if (s.overflow > 1) fail(`aquarium plan @${width}: overflow ${s.overflow}`);
        if (s.unlabeled.length) fail(`aquarium plan @${width}: unlabeled controls`);
        const shot = join(outDir, `aquarium-plan-${width}.png`);
        await page.screenshot({ path: shot, fullPage: false });
        scenarios.aquariumPlan.push({ width, savedPlan: (await page.locator("body").innerText()).includes("Latest saved plan"), serious: serious.length, overflow: s.overflow, screenshot: shot });
      }
      const delForm = page.locator('form:has(input[name="action"][value="delete"])');
      if ((await delForm.count()) === 1) await clickWait(page, delForm.locator('button[type="submit"]'));

      // Knowledge draft -> submit -> review form -> approve scenario.
      await page.goto(`${baseUrl}/fa/manage/knowledge/`, { waitUntil: "networkidle" });
      await page.selectOption("#kn-domain", "water-parameters");
      const reviewSuffix = `${width}-${Date.now()}`;
      await page.fill("#kn-fa-title", `A11y Review Guide ${reviewSuffix}`);
      await page.fill("#kn-fa-slug", `a11y-review-${reviewSuffix}`);
      await page.fill("#kn-fa-summary", "خلاصه");
      await page.fill("#kn-fa-body", "متن آزمایشی برای بررسی دسترس‌پذیری.");
      await clickWait(page, page.locator('form:has(#kn-fa-title) button[type="submit"]'));
      const sourceForm = page.locator('form:has(input[name="action"][value="add_source"])');
      if ((await sourceForm.count()) === 1) {
        await sourceForm.locator('input[name="title"]').fill("A11y source");
        await sourceForm.locator('input[name="url"]').fill("https://example.test/a11y");
        await clickWait(page, sourceForm.locator('button[type="submit"]'));
      }
      const submitForm = page.locator('form:has(input[name="action"][value="submit"])');
      if ((await submitForm.count()) === 1) await clickWait(page, submitForm.locator('button[type="submit"]'));
      const reviewForm = page.locator('form:has(input[name="action"][value="review"])');
      const reviewVisible = (await reviewForm.count()) === 1;
      if (reviewVisible) {
        const axe1 = await runAxe(page);
        const serious1 = axe1.violations.filter((i) => i.impact === "critical" || i.impact === "serious");
        if (serious1.length) fail(`knowledge review form @${width}: ${serious1.map((i) => i.id).join(", ")}`);
        await reviewForm.locator('select[name="decision"]').selectOption("approved");
        await reviewForm.locator('input[name="reviewer_name"]').fill("A11y Editor");
        await clickWait(page, reviewForm.locator('button[type="submit"]'));
      }
      const publishForm = page.locator('form:has(input[name="action"][value="publish"])');
      const publishVisible = (await publishForm.count()) === 1;
      const axeApproved = await runAxe(page);
      const seriousApproved = axeApproved.violations.filter((i) => i.impact === "critical" || i.impact === "serious");
      if (seriousApproved.length) fail(`knowledge approved form @${width}: ${seriousApproved.map((i) => i.id).join(", ")}`);
      const sKn = await structure(page);
      if (sKn.overflow > 1) fail(`knowledge management @${width}: overflow ${sKn.overflow}`);
      scenarios.knowledgeReview.push({ width, reviewFormVisible: reviewVisible, publishFormVisible: publishVisible, serious: seriousApproved.length, overflow: sKn.overflow });

      // SEO growth audit/approve/apply + GSC forms scenario.
      await page.goto(`${baseUrl}/fa/growth/`, { waitUntil: "networkidle" });
      const rebuild = page.locator('form:has(input[name="action"][value="rebuild_audit"]) button[type="submit"]');
      if ((await rebuild.count()) === 1) await clickWait(page, rebuild.first());
      const approve = page.locator('form:has(input[name="action"][value="approve"]) button[type="submit"]');
      const approveVisible = (await approve.count()) > 0;
      if (approveVisible) await clickWait(page, approve.first());
      const apply = page.locator('form:has(input[name="action"][value="apply"]) button[type="submit"]');
      let applyDone = false;
      if ((await apply.count()) > 0) {
        await clickWait(page, apply.first());
        applyDone = (await page.locator("body").innerText()).includes("Applied");
      }
      {
        const axeResult = await runAxe(page);
        const serious = axeResult.violations.filter((i) => i.impact === "critical" || i.impact === "serious");
        const s = await structure(page);
        if (serious.length) fail(`SEO growth @${width}: ${serious.map((i) => i.id).join(", ")}`);
        if (s.overflow > 1) fail(`SEO growth @${width}: overflow ${s.overflow}`);
        if (s.unlabeled.length) fail(`SEO growth @${width}: unlabeled controls`);
        const shot = join(outDir, `growth-${width}.png`);
        await page.screenshot({ path: shot, fullPage: false });
        const growthText = await page.locator("body").innerText();
        scenarios.seoGrowth.push({
          width,
          approveVisible,
          applyDone,
          gscConnectionListed: growthText.includes("Tokens stored"),
          gscFormsPresent: (await page.locator('form:has(input[name="action"][value="connect_gsc"])').count()) > 0,
          serious: serious.length,
          overflow: s.overflow,
          screenshot: shot,
        });
      }
    } catch (error) {
      fail(`scenario @${width}: ${String(error?.message || error)}`);
    } finally {
      await ctx.close();
    }
  }
} finally {
  await browser.close();
}

const coverage = {
  viewports,
  publicPaths: publicPaths.length,
  adminPaths: adminPaths.length,
  matrixCases: results.length,
  screenshots: results.filter((r) => r.screenshot).length,
  axeRuns: results.length + scenarios.knowledgeReview.length + scenarios.seoGrowth.length + scenarios.assistantConversation.length + scenarios.aquariumPlan.length + scenarios.compatibilityResult.length,
  keyboardChecks: scenarios.menus.filter((m) => m.kind === "keyboard").length,
  menuChecks: scenarios.menus.filter((m) => !m.kind).length,
  dialogChecks: scenarios.dialogs.length,
  formErrorChecks: scenarios.formErrors.length,
  reducedMotionChecks: scenarios.reducedMotion.length,
  assistantConversationChecks: scenarios.assistantConversation.length,
  compatibilityResultChecks: scenarios.compatibilityResult.length,
  aquariumPlanChecks: scenarios.aquariumPlan.length,
  knowledgeReviewChecks: scenarios.knowledgeReview.length,
  seoGrowthChecks: scenarios.seoGrowth.length,
};
const summary = {
  baseUrl,
  executablePath,
  browserVersion,
  playwrightVersion: "1.66.0",
  engine: "axe-core",
  axeVersion: axe.version,
  viewports,
  paths: publicPaths,
  adminPaths,
  coverage,
  scenarios,
  results,
  failures,
  passed: failures.length === 0,
};
writeFileSync(join(outDir, "results-a11y.json"), JSON.stringify(summary, null, 2));
console.log(JSON.stringify({ passed: summary.passed, browserVersion, axeVersion: axe.version, coverage, failures: failures.slice(0, 30) }, null, 2));
process.exit(summary.passed ? 0 : 1);
