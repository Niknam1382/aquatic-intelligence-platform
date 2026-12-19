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

  // Authenticated A6 management and owner workflows.
  {
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    const page = await context.newPage();
    attachDiagnostics(page);
    const ownerEmail = seed.owner_email || "owner@example.com";
    const ownerPassword = seed.owner_password || "OwnerStrongPass!2026";
    const submitAndWait = async () => {
      await Promise.all([
        page.waitForNavigation({ waitUntil: "domcontentloaded" }).catch(() => null),
        page.locator('form button[type="submit"]').first().click(),
      ]);
    };
    try {
      await page.goto(`${baseUrl}/fa/account/login/?next=/fa/manage/species/`, {
        waitUntil: "domcontentloaded",
      });
      await page.fill('input[name="email"]', ownerEmail);
      await page.fill('input[name="password"]', ownerPassword);
      await Promise.all([
        page.waitForLoadState("domcontentloaded"),
        page.locator('form button[type="submit"]').first().click(),
      ]);
      await page.waitForLoadState("networkidle").catch(() => null);
      check(!page.url().includes("/account/login/"), `owner login failed: ${page.url()}`);
      step("owner-login");

      // Species management: create draft, translate, add source/range, review, publish.
      const speciesList = await page.goto(`${baseUrl}/fa/manage/species/`, {
        waitUntil: "domcontentloaded",
      });
      check(speciesList?.status() === 200, `species manage list status ${speciesList?.status()}`);
      await page.fill("#sp-name", "Acceptance Shrimp");
      await page.fill("#sp-genus", "Caridina");
      await page.fill("#sp-family", "Atyidae");
      await Promise.all([
        page.waitForNavigation({ waitUntil: "domcontentloaded" }).catch(() => null),
        page.locator('form:has(#sp-name) button[type="submit"]').click(),
      ]);
      check(/\/fa\/manage\/species\/[0-9a-f-]{36}\//.test(page.url()), `species create failed: ${page.url()}`);
      const speciesManageUrl = page.url();
      // Persian and English translations.
      for (const t of [
        { lang: "fa", name: "میگوی پذیرش", slug: "acceptance-shrimp-fa" },
        { lang: "en", name: "Acceptance Shrimp", slug: "acceptance-shrimp-en" },
      ]) {
        const form = page.locator('form:has(input[name="action"][value="translation"])');
        await form.locator('select[name="language"]').selectOption(t.lang);
        await form.locator('input[name="common_name"]').fill(t.name);
        await form.locator('input[name="slug"]').fill(t.slug);
        await form.locator('textarea[name="description"]').fill("پروفایل پذیرش برای آزمون مرورگر");
        await form.locator('textarea[name="care_summary"]').fill("نگهداری ساده");
        await Promise.all([
          page.waitForNavigation({ waitUntil: "domcontentloaded" }).catch(() => null),
          form.locator('button[type="submit"]').click(),
        ]);
      }
      const rangeForm = page.locator('form:has(input[name="action"][value="range"])');
      await rangeForm.locator('select[name="parameter"]').selectOption("temperature");
      await rangeForm.locator('input[name="min_value"]').fill("20");
      await rangeForm.locator('input[name="max_value"]').fill("24");
      await Promise.all([
        page.waitForNavigation({ waitUntil: "domcontentloaded" }).catch(() => null),
        rangeForm.locator('button[type="submit"]').click(),
      ]);
      const refForm = page.locator('form:has(input[name="action"][value="reference"])');
      await refForm.locator('input[name="title"]').fill("Acceptance reference");
      await refForm.locator('input[name="url"]').fill("https://example.test/acceptance-ref");
      await Promise.all([
        page.waitForNavigation({ waitUntil: "domcontentloaded" }).catch(() => null),
        refForm.locator('button[type="submit"]').click(),
      ]);
      await Promise.all([
        page.waitForNavigation({ waitUntil: "domcontentloaded" }).catch(() => null),
        page.locator('form:has(input[name="action"][value="submit"]) button[type="submit"]').click(),
      ]);
      const reviewSpeciesForm = page.locator('form:has(input[name="action"][value="review"])');
      await reviewSpeciesForm.locator('select[name="decision"]').selectOption("approve");
      await Promise.all([
        page.waitForNavigation({ waitUntil: "domcontentloaded" }).catch(() => null),
        reviewSpeciesForm.locator('button[type="submit"]').click(),
      ]);
      await Promise.all([
        page.waitForNavigation({ waitUntil: "domcontentloaded" }).catch(() => null),
        page.locator('form:has(input[name="action"][value="publish"]) button[type="submit"]').click(),
      ]);
      const speciesText = await page.locator("body").innerText();
      check(speciesText.includes("published"), "species was not published in management view");
      check(page.url() === speciesManageUrl, "species management left detail page");
      const publicSpecies = await page.goto(`${baseUrl}/fa/species/acceptance-shrimp-fa/`, {
        waitUntil: "domcontentloaded",
      });
      check(publicSpecies?.status() === 200, `public new species status ${publicSpecies?.status()}`);
      await page.goto(`${baseUrl}/fa/species/?q=پذيرش`, { waitUntil: "domcontentloaded" });
      check((await page.locator("body").innerText()).includes("میگوی پذیرش"), "Persian search did not find new species");
      await page.screenshot({ path: join(outDir, "manage-species-published-fa.png"), fullPage: false });
      step("species-management-lifecycle");

      // Knowledge management: create draft, add source, review, publish, public search.
      const knowledgeList = await page.goto(`${baseUrl}/fa/manage/knowledge/`, {
        waitUntil: "domcontentloaded",
      });
      check(knowledgeList?.status() === 200, `knowledge manage list status ${knowledgeList?.status()}`);
      await page.selectOption("#kn-domain", "water-parameters");
      await page.fill("#kn-fa-title", "راهنمای پذیرش آب");
      await page.fill("#kn-fa-slug", "acceptance-water-guide");
      await page.fill("#kn-fa-summary", "خلاصه پذیرش برای جستجو");
      await page.fill("#kn-fa-body", "دمای مناسب میگو در آب شیرین پایدار است.");
      await Promise.all([
        page.waitForNavigation({ waitUntil: "domcontentloaded" }).catch(() => null),
        page.locator('form:has(#kn-fa-title) button[type="submit"]').click(),
      ]);
      check(/\/fa\/manage\/knowledge\/[0-9a-f-]{36}\//.test(page.url()), `knowledge create failed: ${page.url()}`);
      const sourceForm = page.locator('form:has(input[name="action"][value="add_source"])');
      await sourceForm.locator('input[name="title"]').fill("Acceptance source");
      await sourceForm.locator('input[name="url"]').fill("https://example.test/acceptance-source");
      await Promise.all([
        page.waitForNavigation({ waitUntil: "domcontentloaded" }).catch(() => null),
        sourceForm.locator('button[type="submit"]').click(),
      ]);
      await Promise.all([
        page.waitForNavigation({ waitUntil: "domcontentloaded" }).catch(() => null),
        page.locator('form:has(input[name="action"][value="submit"]) button[type="submit"]').click(),
      ]);
      const reviewKnowledgeForm = page.locator('form:has(input[name="action"][value="review"])');
      await reviewKnowledgeForm.locator('select[name="decision"]').selectOption("approved");
      await reviewKnowledgeForm.locator('input[name="reviewer_name"]').fill("Acceptance Editor");
      await Promise.all([
        page.waitForNavigation({ waitUntil: "domcontentloaded" }).catch(() => null),
        reviewKnowledgeForm.locator('button[type="submit"]').click(),
      ]);
      await Promise.all([
        page.waitForNavigation({ waitUntil: "domcontentloaded" }).catch(() => null),
        page.locator('form:has(input[name="action"][value="publish"]) button[type="submit"]').click(),
      ]);
      const knowledgeText = await page.locator("body").innerText();
      check(knowledgeText.includes("published"), "knowledge article was not published in management view");
      const publicArticle = await page.goto(`${baseUrl}/fa/knowledge/acceptance-water-guide/`, {
        waitUntil: "domcontentloaded",
      });
      check(publicArticle?.status() === 200, `public new article status ${publicArticle?.status()}`);
      await page.goto(`${baseUrl}/fa/knowledge/?q=دما ميو`, { waitUntil: "domcontentloaded" });
      check(
        (await page.locator("body").innerText()).includes("راهنمای پذیرش آب"),
        "Persian search did not find new knowledge article",
      );
      await page.screenshot({ path: join(outDir, "manage-knowledge-published-fa.png"), fullPage: false });
      step("knowledge-management-lifecycle");

      // Aquarium owner workflow: create, add species/equipment/log, save plan, delete.
      const aquariumForm = await page.goto(`${baseUrl}/fa/aquariums/new/`, {
        waitUntil: "domcontentloaded",
      });
      check(aquariumForm?.status() === 200, `aquarium form status ${aquariumForm?.status()}`);
      await page.fill("#aq-name", "Acceptance Tank");
      await page.fill("#aq-length", "60");
      await page.fill("#aq-width", "30");
      await page.fill("#aq-height", "30");
      await page.fill("#aq-temp", "23");
      await page.fill("#aq-substrate", "Sand");
      await Promise.all([
        page.waitForNavigation({ waitUntil: "domcontentloaded" }).catch(() => null),
        page.locator('form:has(#aq-name) button[type="submit"]').click(),
      ]);
      check(/\/fa\/aquariums\/[0-9a-f-]{36}\//.test(page.url()), `aquarium create failed: ${page.url()}`);
      const addSpeciesForm = page.locator('form:has(input[name="action"][value="add_species"])');
      await addSpeciesForm.locator('select[name="species_id"]').selectOption(seed.species_ids[0]);
      await addSpeciesForm.locator('input[name="count"]').fill("2");
      await Promise.all([
        page.waitForNavigation({ waitUntil: "domcontentloaded" }).catch(() => null),
        addSpeciesForm.locator('button[type="submit"]').click(),
      ]);
      const equipForm = page.locator('form:has(input[name="action"][value="add_equipment"])');
      await equipForm.locator('input[name="name"]').fill("Acceptance Heater");
      await Promise.all([
        page.waitForNavigation({ waitUntil: "domcontentloaded" }).catch(() => null),
        equipForm.locator('button[type="submit"]').click(),
      ]);
      const parameterForm = page.locator('form:has(input[name="action"][value="add_parameter"])');
      await parameterForm.locator('input[name="temperature_c"]').fill("23");
      await parameterForm.locator('input[name="ph"]').fill("7.2");
      await parameterForm.locator('input[name="note"]').fill("acceptance log");
      await Promise.all([
        page.waitForNavigation({ waitUntil: "domcontentloaded" }).catch(() => null),
        parameterForm.locator('button[type="submit"]').click(),
      ]);
      await Promise.all([
        page.waitForNavigation({ waitUntil: "domcontentloaded" }).catch(() => null),
        page.locator('form:has(input[name="action"][value="save_plan"]) button[type="submit"]').click(),
      ]);
      const aquariumText = await page.locator("body").innerText();
      check(aquariumText.includes("Acceptance Heater"), "aquarium equipment was not added");
      check(aquariumText.includes("pH 7.2"), "aquarium parameter log was not added");
      check(aquariumText.includes("Latest saved plan"), "aquarium plan snapshot was not saved");
      await page.screenshot({ path: join(outDir, "aquarium-plan-fa.png"), fullPage: false });
      await Promise.all([
        page.waitForNavigation({ waitUntil: "domcontentloaded" }).catch(() => null),
        page.locator('form:has(input[name="action"][value="delete"]) button[type="submit"]').click(),
      ]);
      check(!(await page.locator("body").innerText()).includes("Acceptance Tank"), "aquarium was not deleted");
      step("aquarium-owner-workflow");

      // Growth dashboard: deterministic audit, human approval, learning topics.
      const growth = await page.goto(`${baseUrl}/fa/growth/`, { waitUntil: "domcontentloaded" });
      check(growth?.status() === 200, `growth dashboard status ${growth?.status()}`);
      await Promise.all([
        page.waitForNavigation({ waitUntil: "domcontentloaded" }).catch(() => null),
        page.locator('form:has(input[name="action"][value="rebuild_audit"]) button[type="submit"]').click(),
      ]);
      check((await page.locator("body").innerText()).includes("Audit rebuilt"), "growth audit did not run");
      const approveButton = page.locator('form:has(input[name="action"][value="approve"]) button[type="submit"]');
      if ((await approveButton.count()) > 0) {
        await Promise.all([
          page.waitForNavigation({ waitUntil: "domcontentloaded" }).catch(() => null),
          approveButton.first().click(),
        ]);
        check(
          (await page.locator('form:has(input[name="action"][value="apply"])').count()) > 0,
          "approved SEO suggestion did not show apply action",
        );
      }
      const learning = await page.goto(`${baseUrl}/fa/growth/?learn=descriptions`, {
        waitUntil: "domcontentloaded",
      });
      check(learning?.status() === 200, `SEO learning page status ${learning?.status()}`);
      const learningItems = page.locator('section[aria-labelledby="learning-title"] dl.detail-list dd');
      const learningCount = await learningItems.count();
      const learningText = (await learningItems.allInnerTexts()).join(" ").trim();
      check(learningCount >= 5 && learningText.length > 20, "SEO learning answer missing");
      await page.screenshot({ path: join(outDir, "growth-dashboard-fa.png"), fullPage: false });
      step("growth-audit-and-learning");

      // AI configuration page: provider form is write-only and workflow save works.
      const aiManage = await page.goto(`${baseUrl}/fa/manage/ai/`, { waitUntil: "domcontentloaded" });
      check(aiManage?.status() === 200, `AI manage status ${aiManage?.status()}`);
      const keyValue = await page.locator("#provider-key").inputValue();
      check(keyValue === "", "AI provider key field was prefilled");
      // Attribute selectors on two inputs with the same name/value do not combine; locate by hidden code input.
      const aquaticForm = page.locator('form:has(input[name="code"][value="aquatic_expert"])');
      check((await aquaticForm.count()) === 1, "aquatic_expert workflow form missing");
      await Promise.all([
        page.waitForNavigation({ waitUntil: "domcontentloaded" }).catch(() => null),
        aquaticForm.locator('button[type="submit"]').click(),
      ]);
      check(
        (await page.locator("body").innerText()).includes("Workflow configuration saved"),
        "AI workflow configuration was not saved",
      );
      step("ai-configuration-view");
    } catch (error) {
      failures.push(`authenticated workflow error: ${String(error?.message || error)}`);
    } finally {
      await context.close();
    }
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
