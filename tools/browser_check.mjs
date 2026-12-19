// Browser verification for the Mission A1 shell.
// Uses playwright-core with a locally installed Chromium-based browser.
// Viewport simulation is not physical-device testing.
import { existsSync, mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { chromium } from "playwright-core";

const args = process.argv.slice(2);
function argValue(name, fallback) {
  const index = args.indexOf(name);
  return index >= 0 && args[index + 1] ? args[index + 1] : fallback;
}

const baseUrl = argValue("--base-url", "http://127.0.0.1:8000").replace(/\/$/, "");
const outDir = argValue("--out-dir", join(process.cwd(), "docs", "reports", "artifacts", "a1-browser"));
const englishDisabled = args.includes("--english-disabled");
const viewports = [320, 390, 768, 1440];
const languages = [
  { code: "fa", dir: "rtl" },
  { code: "en", dir: "ltr" },
];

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
const results = [];
const failures = [];

function check(condition, message, context) {
  if (!condition) {
    failures.push(`${context}: ${message}`);
  }
}

function attachDiagnostics(page, context, expectedStatuses = [], expectedUrls = []) {
  const consoleErrors = [];
  const pageErrors = [];
  const failedRequests = [];
  const badResponses = [];
  page.on("console", (message) => {
    if (message.type() === "error") {
      const location = message.location();
      const url = location.url || "unknown";
      const expectedNotFound =
        expectedStatuses.includes(404) &&
        message.text().includes("status of 404") &&
        expectedUrls.some((expected) => url === expected);
      if (!expectedNotFound) consoleErrors.push(`${message.text()} [${url}]`);
    }
  });
  page.on("pageerror", (error) => pageErrors.push(String(error)));
  page.on("requestfailed", (request) => {
    const url = request.url();
    if (!url.endsWith("/favicon.ico")) {
      failedRequests.push(`${url} (${request.failure()?.errorText ?? "failed"})`);
    }
  });
  page.on("response", (response) => {
    const status = response.status();
    const url = response.url();
    if (status >= 400 && !url.endsWith("/favicon.ico") && !expectedStatuses.includes(status)) {
      badResponses.push(`${status} ${url}`);
    }
  });
  return {
    assertClean() {
      check(consoleErrors.length === 0, `console errors: ${consoleErrors.join(" | ")}`, context);
      check(pageErrors.length === 0, `page errors: ${pageErrors.join(" | ")}`, context);
      check(failedRequests.length === 0, `failed requests: ${failedRequests.join(" | ")}`, context);
      check(badResponses.length === 0, `bad responses: ${badResponses.join(" | ")}`, context);
    },
  };
}

async function checkNoOverflow(page, context) {
  const metrics = await page.evaluate(() => ({
    innerWidth: window.innerWidth,
    docScrollWidth: document.documentElement.scrollWidth,
    bodyScrollWidth: document.body.scrollWidth,
    docClientWidth: document.documentElement.clientWidth,
  }));
  check(
    metrics.docScrollWidth <= metrics.innerWidth + 1 &&
      metrics.bodyScrollWidth <= metrics.innerWidth + 1 &&
      metrics.docClientWidth <= metrics.innerWidth + 1,
    `horizontal overflow: ${JSON.stringify(metrics)}`,
    context,
  );
  return metrics;
}

async function checkStructure(page, context, language) {
  const info = await page.evaluate(() => {
    const ids = [...document.querySelectorAll("[id]")].map((element) => element.id);
    const duplicates = ids.filter((id, index) => ids.indexOf(id) !== index);
    return {
      lang: document.documentElement.lang,
      dir: document.documentElement.dir,
      h1Count: document.querySelectorAll("h1").length,
      hasMain: Boolean(document.querySelector("main#main")),
      hasSkipLink: Boolean(document.querySelector("a.skip-link")),
      duplicateIds: [...new Set(duplicates)],
      activeLang: document.querySelector(".lang-link[aria-current='page']")?.getAttribute("lang") ?? null,
      buttonsWithoutName: [...document.querySelectorAll("button")].filter((button) => {
        const name = button.getAttribute("aria-label") || button.textContent.trim();
        return !name;
      }).length,
    };
  });
  check(info.lang === language.code, `html lang is ${info.lang}`, context);
  check(info.dir === language.dir, `html dir is ${info.dir}`, context);
  check(info.h1Count === 1, `expected one h1, found ${info.h1Count}`, context);
  check(info.hasMain, "main#main is missing", context);
  check(info.hasSkipLink, "skip link is missing", context);
  check(info.duplicateIds.length === 0, `duplicate ids: ${info.duplicateIds.join(", ")}`, context);
  check(info.activeLang === language.code, `active language link is ${info.activeLang}`, context);
  check(info.buttonsWithoutName === 0, `${info.buttonsWithoutName} button(s) have no accessible name`, context);
  return info;
}

async function checkTheme(page, context) {
  const initial = await page.evaluate(() => ({
    theme: document.documentElement.dataset.theme,
    bg: getComputedStyle(document.documentElement).getPropertyValue("--bg").trim(),
    primary: getComputedStyle(document.documentElement).getPropertyValue("--primary").trim(),
  }));
  check(initial.theme === "system", `initial theme is ${initial.theme}`, context);
  check(initial.bg.length > 0 && initial.primary.length > 0, "theme tokens are missing", context);

  await page.locator(".theme-button").click();
  await page.waitForLoadState("networkidle");
  const dark = await page.evaluate(() => ({
    theme: document.documentElement.dataset.theme,
    bg: getComputedStyle(document.documentElement).getPropertyValue("--bg").trim(),
    cookie: document.cookie,
  }));
  check(dark.theme === "dark", `after toggle theme is ${dark.theme}`, context);
  check(dark.bg === "#051211", `dark --bg is ${dark.bg}`, context);
  check(dark.cookie.includes("aip_theme=dark"), "aip_theme=dark cookie is missing", context);

  await page.locator(".theme-button").click();
  await page.waitForLoadState("networkidle");
  const light = await page.evaluate(() => ({
    theme: document.documentElement.dataset.theme,
    bg: getComputedStyle(document.documentElement).getPropertyValue("--bg").trim(),
  }));
  check(light.theme === "light", `after second toggle theme is ${light.theme}`, context);
  check(light.bg === "#f3f7f6", `light --bg is ${light.bg}`, context);
  check(dark.bg !== light.bg, "light and dark --bg tokens are identical", context);
  return { initial, dark, light };
}

async function checkInteractions(page, context, language) {
  // Menu disclosure and anchor navigation.
  await page.locator("summary.menu-button").click();
  const menuOpen = await page.locator("details.nav-menu").evaluate((element) => element.open);
  check(menuOpen, "navigation menu did not open", context);
  await page.locator(".nav-panel a[href='#foundation']").click();
  await page.waitForTimeout(100);
  check(page.url().endsWith("#foundation"), `anchor navigation ended at ${page.url()}`, context);

  // HTMX status refresh.
  const statusResponse = page.waitForResponse(
    (response) => response.url().includes(`/${language.code}/status/`) && response.status() === 200,
    { timeout: 5000 },
  );
  await page.locator("button[hx-get]").click();
  const response = await statusResponse;
  check(response.status() === 200, "HTMX status refresh did not return 200", context);
  await page.waitForTimeout(150);
  const statusPanel = await page.locator("#status-panel").count();
  check(statusPanel === 1, "status panel missing after HTMX refresh", context);

  // Alpine CSP notice dismissal.
  const notice = page.locator(".notice");
  check(await notice.isVisible(), "Alpine notice is not visible initially", context);
  await page.locator(".notice-close").click();
  await page.waitForTimeout(100);
  check(!(await notice.isVisible()), "Alpine notice did not hide after dismiss", context);

  // Keyboard: reload for a clean sequential focus start, then Tab focuses the skip link.
  await page.goto(`${baseUrl}/${language.code}/`, { waitUntil: "networkidle" });
  await page.keyboard.press("Tab");
  const focused = await page.evaluate(() => document.activeElement?.className ?? "");
  check(focused.includes("skip-link"), `first Tab focused "${focused}" instead of skip-link`, context);
  await page.keyboard.press("Enter");
  await page.waitForTimeout(100);
  const activeId = await page.evaluate(() => document.activeElement?.id ?? "");
  check(activeId === "main", `skip link moved focus to "${activeId}" instead of main`, context);
}

async function runNormal(browser) {
  for (const width of viewports) {
    for (const language of languages) {
      const contextLabel = `${language.code}@${width}`;
      const context = await browser.newContext({
        viewport: { width, height: 900 },
        colorScheme: "light",
        reducedMotion: "no-preference",
      });
      const page = await context.newPage();
      const diagnostics = attachDiagnostics(page, contextLabel);
      const response = await page.goto(`${baseUrl}/${language.code}/`, { waitUntil: "networkidle" });
      check(response?.status() === 200, `page status is ${response?.status()}`, contextLabel);
      const structure = await checkStructure(page, contextLabel, language);
      const overflow = await checkNoOverflow(page, contextLabel);
      const theme = await checkTheme(page, contextLabel);
      await checkInteractions(page, contextLabel, language);
      diagnostics.assertClean();
      const screenshot = join(outDir, `${language.code}-${width}.png`);
      await page.screenshot({ path: screenshot, fullPage: true });
      results.push({
        mode: "normal",
        viewport: width,
        language: language.code,
        dir: language.dir,
        status: response?.status(),
        structure,
        overflow,
        theme,
        screenshot,
      });
      await context.close();
    }
  }

  // Reduced-motion check at one viewport.
  const reducedContext = await browser.newContext({
    viewport: { width: 390, height: 900 },
    reducedMotion: "reduce",
  });
  const reducedPage = await reducedContext.newPage();
  await reducedPage.goto(`${baseUrl}/fa/`, { waitUntil: "networkidle" });
  const reduced = await reducedPage.evaluate(() => {
    const button = document.querySelector(".btn-primary");
    const style = button ? getComputedStyle(button) : null;
    return {
      matches: window.matchMedia("(prefers-reduced-motion: reduce)").matches,
      transitionDuration: style?.transitionDuration ?? "",
      animationDuration: style?.animationDuration ?? "",
    };
  });
  check(reduced.matches, "reduced-motion media query did not match", "reduced-motion");
  check(
    reduced.transitionDuration === "1e-06s" || reduced.transitionDuration === "0.000001s" || reduced.transitionDuration === "0s",
    `reduced-motion transition duration is ${reduced.transitionDuration}`,
    "reduced-motion",
  );
  results.push({ mode: "reduced-motion", viewport: 390, ...reduced });
  await reducedContext.close();
}

async function runEnglishDisabled(browser) {
  for (const width of viewports) {
    const contextLabel = `english-disabled@${width}`;
    const context = await browser.newContext({ viewport: { width, height: 900 } });
    const page = await context.newPage();
    const diagnostics = attachDiagnostics(page, contextLabel, [404], [`${baseUrl}/en/`]);
    const response = await page.goto(`${baseUrl}/en/`, { waitUntil: "networkidle" });
    check(response?.status() === 404, `/en/ status is ${response?.status()} instead of 404`, contextLabel);
    const bodyText = await page.locator("body").innerText();
    check(
      bodyText.includes("This language is not available."),
      "English-disabled page does not show the unavailable message",
      contextLabel,
    );
    const overflow = await checkNoOverflow(page, contextLabel);
    const fragment = await context.request.get(`${baseUrl}/en/status/`);
    check(fragment.status() === 404, `/en/status/ status is ${fragment.status()} instead of 404`, contextLabel);
    const faResponse = await page.goto(`${baseUrl}/fa/`, { waitUntil: "networkidle" });
    check(faResponse?.status() === 200, `/fa/ status is ${faResponse?.status()}`, contextLabel);
    const englishLinkCount = await page.locator("a[href='/en/']").count();
    check(englishLinkCount === 0, "Persian page still links to disabled English", contextLabel);
    diagnostics.assertClean();
    const screenshot = join(outDir, `english-disabled-${width}.png`);
    await page.goto(`${baseUrl}/en/`, { waitUntil: "networkidle" });
    await page.screenshot({ path: screenshot, fullPage: true });
    results.push({
      mode: "english-disabled",
      viewport: width,
      enStatus: response?.status(),
      enFragmentStatus: fragment.status(),
      faStatus: faResponse?.status(),
      englishLinkCount,
      overflow,
      screenshot,
    });
    await context.close();
  }
}

const browser = await chromium.launch({ executablePath, headless: true });
const browserVersion = browser.version();
try {
  if (englishDisabled) {
    await runEnglishDisabled(browser);
  } else {
    await runNormal(browser);
  }
} finally {
  await browser.close();
}

const summary = {
  baseUrl,
  executablePath,
  browserVersion,
  mode: englishDisabled ? "english-disabled" : "normal",
  viewports,
  results,
  failures,
  passed: failures.length === 0,
};
writeFileSync(join(outDir, englishDisabled ? "results-english-disabled.json" : "results.json"), JSON.stringify(summary, null, 2));
console.log(JSON.stringify({ passed: summary.passed, checks: results.length, failures }, null, 2));
process.exit(summary.passed ? 0 : 1);
