// A6 intelligence layer browser E2E verification (real Django + PostgreSQL + Redis).
// Uses playwright-core with a locally installed Chromium-based browser.
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { chromium } from "playwright-core";

const args = process.argv.slice(2);
function argValue(name, fallback) {
  const index = args.indexOf(name);
  return index >= 0 && args[index + 1] ? args[index + 1] : fallback;
}

const baseUrl = argValue("--base-url", "http://127.0.0.1:8010").replace(/\/$/, "");
const outDir = argValue(
  "--out-dir",
  join(process.cwd(), "docs", "reports", "artifacts", "a6-browser"),
);
const seedFile = argValue("--seed-file", join(process.cwd(), "a6-e2e-seed.json"));
const seed = JSON.parse(readFileSync(seedFile, "utf-8"));

const viewports = [320, 768, 1280];
const languages = [
  { code: "fa", dir: "rtl", species: seed.species_fa_slug, article: seed.article_fa_slug },
  { code: "en", dir: "ltr", species: seed.species_en_slug, article: seed.article_en_slug },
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
const failures = [];
const workflow = [];
const viewportResults = [];
const diagnostics = { consoleErrors: [], pageErrors: [], failedRequests: [], badResponses: [] };

function check(condition, message) {
  if (!condition) failures.push(message);
}
function step(name, detail = {}) {
  workflow.push({ step: name, ok: true, ...detail });
}
function attachDiagnostics(page) {
  page.on("console", (message) => {
    if (message.type() !== "error") return;
    const loc = message.location().url || "unknown";
    if (loc.endsWith("/favicon.ico")) return;
    diagnostics.consoleErrors.push(`${message.text()} [${loc}]`);
  });
  page.on("pageerror", (error) => diagnostics.pageErrors.push(String(error)));
  page.on("requestfailed", (request) => {
    if (!request.url().endsWith("/favicon.ico")) {
      diagnostics.failedRequests.push(`${request.url()} (${request.failure()?.errorText ?? "failed"})`);
    }
  });
  page.on("response", (response) => {
    const status = response.status();
    const url = response.url();
    if (status >= 400 && !url.endsWith("/favicon.ico")) {
      diagnostics.badResponses.push(`${status} ${url}`);
    }
  });
}

const browser = await chromium.launch({
  headless: true,
  executablePath,
  args: ["--no-sandbox", "--disable-dev-shm-usage"],
});

try {
  // Render, direction, and responsive overflow checks per page, language, and viewport.
  for (const language of languages) {
    const targets = [
      { name: "species-list", path: `/${language.code}/species/`, heading: "h1" },
      { name: "species-detail", path: `/${language.code}/species/${language.species}/`, heading: "h1" },
      { name: "knowledge-list", path: `/${language.code}/knowledge/`, heading: "h1" },
      { name: "knowledge-detail", path: `/${language.code}/knowledge/${language.article}/`, heading: "h1" },
      { name: "compatibility", path: `/${language.code}/compatibility/`, heading: "h1" },
      { name: "assistant", path: `/${language.code}/assistant/`, heading: "h1" },
    ];
    for (const width of viewports) {
      const context = await browser.newContext({ viewport: { width, height: 900 } });
      const page = await context.newPage();
      attachDiagnostics(page);
      for (const target of targets) {
        const response = await page.goto(`${baseUrl}${target.path}`, { waitUntil: "domcontentloaded" });
        const info = await page.evaluate(() => ({
          lang: document.documentElement.lang,
          dir: document.documentElement.dir,
          overflow: document.documentElement.scrollWidth > window.innerWidth + 1,
          hasHeading: Boolean(document.querySelector("h1")),
        }));
        const shot = join(outDir, `${target.name}-${language.code}-${width}.png`);
        await page.screenshot({ path: shot, fullPage: false });
        const ok =
          response?.status() === 200 &&
          info.lang === language.code &&
          info.dir === language.dir &&
          !info.overflow &&
          info.hasHeading;
        check(
          ok,
          `${target.name} ${language.code} @${width}: status=${response?.status()} lang=${info.lang} dir=${info.dir} overflow=${info.overflow} heading=${info.hasHeading}`,
        );
        viewportResults.push({
          page: target.name,
          language: language.code,
          direction: language.dir,
          width,
          lang: info.lang,
          dir: info.dir,
          horizontalOverflow: info.overflow,
          status: response?.status(),
          screenshot: shot,
          ok,
        });
      }
      await context.close();
    }
    step("public-pages-rendered", { language: language.code });
  }

  // Compatibility checker: deterministic incompatible result via the real form.
  {
    const context = await browser.newContext({ viewport: { width: 1024, height: 900 } });
    const page = await context.newPage();
    attachDiagnostics(page);
    await page.goto(`${baseUrl}/fa/compatibility/`, { waitUntil: "domcontentloaded" });
    const boxes = page.locator('input[name="species_id"]');
    check((await boxes.count()) >= 2, "compatibility checker lists fewer than two species");
    await boxes.nth(0).check();
    await boxes.nth(1).check();
    await page.fill("#compat-volume", "60");
    await page.fill("#compat-temp", "22");
    await page.click('button[type="submit"]');
    await page.waitForSelector('.result-badge[data-result="incompatible"]', { timeout: 10000 }).catch(() => {});
    const result = await page.locator(".result-badge").getAttribute("data-result").catch(() => null);
    check(result === "incompatible", `compatibility result was ${result}`);
    await page.screenshot({ path: join(outDir, "compatibility-result-fa.png"), fullPage: false });
    step("compatibility-form-result", { result });
    await context.close();
  }

  // Assistant guest workflow: start conversation and send one message.
  {
    const context = await browser.newContext({ viewport: { width: 1024, height: 900 } });
    const page = await context.newPage();
    attachDiagnostics(page);
    await page.goto(`${baseUrl}/fa/assistant/`, { waitUntil: "domcontentloaded" });
    const startForm = page.locator('form:has(input[name="action"][value="start"])');
    await startForm.locator('button[type="submit"]').click();
    await page.waitForSelector('textarea[name="message"]', { timeout: 10000 });
    await page.fill('textarea[name="message"]', "دمای مناسب میگو چیست؟");
    await page.locator('form:has(input[name="action"][value="send"]) button[type="submit"]').click();
    await page.waitForSelector('[data-role="assistant"]', { timeout: 15000 });
    const assistantText = await page.locator('[data-role="assistant"]').first().innerText();
    check(assistantText.length > 0, "assistant response was empty");
    const citations = await page.locator(".chat-message ol.check-list li").count();
    check(citations > 0, "assistant response had no citations");
    await page.screenshot({ path: join(outDir, "assistant-chat-fa.png"), fullPage: false });
    step("assistant-guest-message", { citations });
    await context.close();
  }

  // Authentication redirects for private A6 pages.
  {
    const context = await browser.newContext({ viewport: { width: 1024, height: 900 } });
    const page = await context.newPage();
    for (const path of ["/fa/aquariums/", "/fa/growth/", "/fa/manage/ai/"]) {
      await page.goto(`${baseUrl}${path}`, { waitUntil: "domcontentloaded" });
      check(
        page.url().includes("/account/login/"),
        `anonymous ${path} did not redirect to login (got ${page.url()})`,
      );
    }
    step("anonymous-redirects");
    await context.close();
  }

  // Keyboard skip-link focus on an A6 page.
  {
    const context = await browser.newContext({ viewport: { width: 1024, height: 900 } });
    const page = await context.newPage();
    await page.goto(`${baseUrl}/fa/species/`, { waitUntil: "domcontentloaded" });
    await page.keyboard.press("Tab");
    const focused = await page.evaluate(() => document.activeElement?.className || "");
    check(focused.includes("skip-link"), `first Tab focused ${focused}`);
    step("keyboard-skip-link");
    await context.close();
  }
} finally {
  await browser.close();
}

const result = {
  passed: failures.length === 0,
  workflowSteps: workflow.length,
  viewportCases: viewportResults.length,
  failures,
  ...diagnostics,
  workflow,
  viewports: viewportResults,
};
writeFileSync(join(outDir, "results-a6.json"), JSON.stringify(result, null, 2));
console.log(
  JSON.stringify(
    {
      passed: result.passed,
      workflowSteps: result.workflowSteps,
      viewportCases: result.viewportCases,
      failures: result.failures,
      consoleErrors: result.consoleErrors,
      pageErrors: result.pageErrors,
      failedRequests: result.failedRequests,
      badResponses: result.badResponses,
    },
    null,
    2,
  ),
);
process.exitCode = result.passed ? 0 : 1;
