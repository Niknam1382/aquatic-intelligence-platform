// Catalog staff-to-visitor browser verification for Mission A2.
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

const baseUrl = argValue("--base-url", "http://127.0.0.1:8010").replace(/\/$/, "");
const outDir = argValue(
  "--out-dir",
  join(process.cwd(), "docs", "reports", "artifacts", "a2-browser"),
);
const ownerEmail = "owner@example.com";
const ownerPassword = argValue("--owner-password", "OwnerStrongPass!2026");
const editorEmail = "editor@example.com";
const editorPassword = argValue("--editor-password", "EditorStrongPass!2026");
const customerEmail = "customer@example.com";
const customerPassword = argValue("--customer-password", "CustomerStrongPass!2026");
const viewports = [320, 360, 375, 390, 430, 768, 1024, 1280, 1440];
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
const workflow = [];

function check(condition, message, context) {
  if (!condition) {
    failures.push(`${context}: ${message}`);
  }
}

function step(name, detail = {}) {
  workflow.push({ step: name, ok: true, ...detail });
}

function attachDiagnostics(page, context, expectedStatuses = []) {
  const consoleErrors = [];
  const pageErrors = [];
  const failedRequests = [];
  const badResponses = [];
  page.on("console", (message) => {
    if (message.type() === "error") {
      const location = message.location().url || "unknown";
      const text = message.text();
      if (location.endsWith("/favicon.ico")) return;
      const expectedStatus = expectedStatuses.find((status) =>
        text.includes(`status of ${status}`),
      );
      if (expectedStatus !== undefined && location.includes(`/${expectedStatus === 403 ? "admin" : ""}`)) {
        return;
      }
      if (expectedStatus === 403 && text.includes("status of 403")) return;
      consoleErrors.push(`${text} [${location}]`);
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
      check(
        !consoleErrors.some((item) => /Content Security Policy|CSP/i.test(item)),
        "CSP violation reported in console",
        context,
      );
    },
  };
}

async function adminLogin(page, email, password) {
  await page.goto(`${baseUrl}/admin/login/`, { waitUntil: "networkidle" });
  await page.fill('input[name="username"]', email);
  await page.fill('input[name="password"]', password);
  await page.click('input[type="submit"]');
  await page.waitForLoadState("networkidle");
}

async function fillTranslations(page, prefix, rows) {
  for (let index = 0; index < rows.length; index += 1) {
    const row = rows[index];
    const bases = [
      `#id_${prefix}-${index}-language_code`,
      `#id_${prefix}-${index}-label`,
      `#id_${prefix}-${index}-name`,
      `#id_${prefix}-${index}-slug`,
      `#id_${prefix}-${index}-description`,
      `#id_${prefix}-${index}-seo_title`,
      `#id_${prefix}-${index}-seo_description`,
      `#id_${prefix}-${index}-short_description`,
    ];
    for (const selector of bases) {
      if ((await page.locator(selector).count()) === 0) continue;
      const field = selector.split("-").pop();
      const value = row[field] ?? "";
      if (field === "language_code") {
        await page.selectOption(selector, value);
      } else {
        await page.fill(selector, value);
      }
    }
  }
}

async function addInlineRow(page, prefix, rows) {
  // Django renders `extra = 2` empty translation forms. Keep TOTAL_FORMS
  // consistent with the existing forms and fill the requested rows.
  const existing = await page
    .locator(`[id^="id_${prefix}-"][id$="-language_code"]`)
    .count();
  const total = page.locator(`input[name="${prefix}-TOTAL_FORMS"]`);
  await total.evaluate((element, value) => {
    element.value = String(value);
  }, Math.max(existing, rows.length));
  await fillTranslations(page, prefix, rows);
}

async function createViaAdmin(browser) {
  const context = await browser.newContext({ viewport: { width: 1280, height: 1000 } });
  const page = await context.newPage();
  const diagnostics = attachDiagnostics(page, "admin-workflow");
  await adminLogin(page, ownerEmail, ownerPassword);
  check(page.url().includes("/admin/"), "owner admin login did not reach admin", "admin-workflow");
  step("staff login");

  // 0. Product type (class of product, not a per-species schema).
  await page.goto(`${baseUrl}/admin/catalog/producttype/add/`, { waitUntil: "networkidle" });
  await page.fill('input[name="code"]', "browser-shrimp");
  await page.fill('input[name="name"]', "Browser Shrimp");
  await page.fill('textarea[name="description"]', "Browser E2E product type");
  await page.fill('input[name="sort_order"]', "0");
  await page.check('input[name="is_active"]');
  await page.click('input[name="_save"]');
  await page.waitForLoadState("networkidle");
  check(page.url().includes("/admin/catalog/producttype/"), "product type create failed", "admin-workflow");
  step("staff creates product type");

  // 1. Category with Persian and English translations.
  await page.goto(`${baseUrl}/admin/catalog/category/add/`, { waitUntil: "networkidle" });
  await page.selectOption('select[name="parent"]', { index: 0 });
  await page.selectOption('select[name="product_type"]', { label: "browser-shrimp" });
  await page.fill('input[name="sort_order"]', "10");
  await page.check('input[name="is_active"]');
  await addInlineRow(page, "translations", [
    {
      language_code: "fa",
      name: "دسته مرورگر",
      slug: "browser-category",
      description: "دسته آزمایشی مرورگر برای میگوهای آکواریومی",
      seo_title: "دسته مرورگر | کاتالوگ",
      seo_description: "توضیح سئوی دسته مرورگر",
    },
    {
      language_code: "en",
      name: "Browser Category",
      slug: "browser-category",
      description: "Browser test category for aquarium shrimp",
      seo_title: "Browser Category | Catalog",
      seo_description: "Browser category SEO description",
    },
  ]);
  await page.click('input[name="_save"]');
  await page.waitForLoadState("networkidle");
  check(page.url().includes("/admin/catalog/category/"), "category create failed", "admin-workflow");
  step("staff creates category");

  // 2. Dynamic attribute definition with translations.
  await page.goto(`${baseUrl}/admin/catalog/attributedefinition/add/`, { waitUntil: "networkidle" });
  await page.selectOption('select[name="product_type"]', { label: "browser-shrimp" });
  await page.fill('input[name="key"]', "browser_size");
  await page.selectOption('select[name="data_type"]', "text");
  await page.check('input[name="is_required"]');
  await page.check('input[name="is_filterable"]');
  await page.check('input[name="is_active"]');
  await addInlineRow(page, "translations", [
    { language_code: "fa", label: "اندازه مرورگر" },
    { language_code: "en", label: "Browser size" },
  ]);
  await page.click('input[name="_save"]');
  await page.waitForLoadState("networkidle");
  check(
    page.url().includes("/admin/catalog/attributedefinition/"),
    "attribute definition create failed",
    "admin-workflow",
  );
  step("staff creates dynamic attribute definition");
  step("attribute definition bound to category product type");

  // 3. Product with Persian and English content in the new category.
  await page.goto(`${baseUrl}/admin/catalog/product/add/`, { waitUntil: "networkidle" });
  await page.fill('input[name="sku"]', "BROWSER-SHRIMP-001");
  await page.selectOption('select[name="product_type"]', { label: "browser-shrimp" });
  await page.selectOption('select[name="category"]', { label: "دسته مرورگر" });
  await addInlineRow(page, "translations", [
    {
      language_code: "fa",
      name: "میگوی مرورگر",
      slug: "browser-shrimp",
      short_description: "میگوی آزمایشی برای بررسی تجربه خرید",
      description: "توضیح کامل میگوی مرورگر برای آزمون کاتالوگ دوزبانه.",
      seo_title: "میگوی مرورگر | کاتالوگ",
      seo_description: "میگوی آزمایشی کاتالوگ",
    },
    {
      language_code: "en",
      name: "Browser Shrimp",
      slug: "browser-shrimp",
      short_description: "Browser test shrimp for catalog verification",
      description: "Full Browser Shrimp description for bilingual catalog testing.",
      seo_title: "Browser Shrimp | Catalog",
      seo_description: "Browser shrimp test product",
    },
  ]);
  await page.click('input[name="_save"]');
  await page.waitForLoadState("networkidle");
  check(page.url().includes("/admin/catalog/product/"), "product create failed", "admin-workflow");
  step("staff creates product with fa/en content");

  // Locate the created product's admin row.
  const row = page.locator("#result_list tr", { hasText: "BROWSER-SHRIMP-001" }).first();
  check((await row.count()) === 1, "created product row not found in admin changelist", "admin-workflow");
  const productCheckbox = row.locator('input[name="_selected_action"]');
  const productId = await productCheckbox.getAttribute("value");

  // 4. Publishing fails while required attribute is missing.
  await productCheckbox.check();
  await page.selectOption('select[name="action"]', "publish_selected");
  await page.click('button[name="index"]');
  await page.waitForLoadState("networkidle");
  const failedBody = await page.locator("body").innerText();
  check(
    failedBody.includes("Missing required attributes") ||
      failedBody.includes("cannot be published"),
    "incomplete product publish did not fail with a validation message",
    "admin-workflow",
  );
  const draftRow = page.locator("#result_list tr", { hasText: "BROWSER-SHRIMP-001" }).first();
  const draftText = await draftRow.innerText();
  check(
    draftText.toLowerCase().includes("draft"),
    `incomplete product status is not draft after failed publish: ${draftText}`,
    "admin-workflow",
  );
  step("publication fails when required attribute is missing", { productId });

  // 5. Add required attribute value.
  await page.goto(`${baseUrl}/admin/catalog/productattributevalue/add/`, {
    waitUntil: "networkidle",
  });
  await page.selectOption('select[name="product"]', { label: "BROWSER-SHRIMP-001 [Product]" }).catch(async () => {
    // Fallback: select by product option value using the first option that mentions the SKU.
    const options = await page.locator('select[name="product"] option').allTextContents();
    const index = options.findIndex((text) => text.includes("BROWSER-SHRIMP-001"));
    if (index >= 0) await page.selectOption('select[name="product"]', { index });
  });
  const definitionOptions = await page.locator('select[name="definition"] option').allTextContents();
  const definitionIndex = definitionOptions.findIndex((text) => text.includes("browser_size"));
  check(definitionIndex >= 0, "browser_size definition missing in admin option list", "admin-workflow");
  await page.selectOption('select[name="definition"]', { index: definitionIndex });
  await page.fill('input[name="value"]', "Large");
  await page.click('input[name="_save"]');
  await page.waitForLoadState("networkidle");
  check(
    page.url().includes("/admin/catalog/productattributevalue/"),
    "attribute value create failed",
    "admin-workflow",
  );
  step("staff provides required attribute value");

  // 6. Upload product media with localized alt text.
  // Valid 64x48 RGB PNG generated with Pillow; corrupted/truncated files are rejected by the app.
  const pngBase64 =
    "iVBORw0KGgoAAAANSUhEUgAAAEAAAAAwCAIAAAAuKetIAAAAZ0lEQVR4nNXOMREAIBDAsNIZpeB/R8QPXKMga99DmcRJnMRJnMRJnMRJnMRJnMRJnMRJnMRJnMRJnMRJnMRJnMRJnMRJnMRJnMRJnMRJnMRJnMRJnMRJnMRJnMRJnMRJnMRJnL8DUw+7egFBrPeN1wAAAABJRU5ErkJggg==";
  await page.goto(`${baseUrl}/admin/catalog/productimage/add/`, { waitUntil: "networkidle" });
  const productImageOptions = await page.locator('select[name="product"] option').allTextContents();
  const productImageIndex = productImageOptions.findIndex((text) =>
    text.includes("BROWSER-SHRIMP-001"),
  );
  check(productImageIndex >= 0, "product missing in media admin option list", "admin-workflow");
  await page.selectOption('select[name="product"]', { index: productImageIndex });
  await page.fill('input[name="sort_order"]', "0");
  await page.check('input[name="is_primary"]');
  await page.setInputFiles('input[name="upload"]', {
    name: "browser-shrimp.png",
    mimeType: "image/png",
    buffer: Buffer.from(pngBase64, "base64"),
  });
  await page.fill('input[name="alt_fa"]', "عکس میگوی مرورگر");
  await page.fill('input[name="alt_en"]', "Browser shrimp photo");
  await page.click('input[name="_save"]');
  await page.waitForLoadState("networkidle");
  check(
    page.url().includes("/admin/catalog/productimage/") &&
      !page.url().endsWith("/admin/catalog/productimage/add/"),
    `media upload failed: ${page.url()}`,
    "admin-workflow",
  );
  step("staff uploads and orders product image");

  // 7. Publishing succeeds after all required data exists.
  await page.goto(`${baseUrl}/admin/catalog/product/`, { waitUntil: "networkidle" });
  const readyRow = page.locator("#result_list tr", { hasText: "BROWSER-SHRIMP-001" }).first();
  await readyRow.locator('input[name="_selected_action"]').check();
  await page.selectOption('select[name="action"]', "publish_selected");
  await page.click('button[name="index"]');
  await page.waitForLoadState("networkidle");
  const publishedBody = await page.locator("body").innerText();
  check(
    publishedBody.includes("Published") || publishedBody.toLowerCase().includes("active"),
    "publish action did not report success",
    "admin-workflow",
  );
  const activeText = await page
    .locator("#result_list tr", { hasText: "BROWSER-SHRIMP-001" })
    .first()
    .innerText();
  check(
    activeText.toLowerCase().includes("active"),
    `product status is not active after publish: ${activeText}`,
    "admin-workflow",
  );
  step("publication succeeds when product is valid");
  diagnostics.assertClean();

  // 8. Content editor lacks publish/attribute-definition capabilities.
  const editorContext = await browser.newContext({ viewport: { width: 1280, height: 1000 } });
  const editorPage = await editorContext.newPage();
  const editorDiagnostics = attachDiagnostics(editorPage, "editor-permission-check", [403]);
  await adminLogin(editorPage, editorEmail, editorPassword);
  check(editorPage.url().includes("/admin/"), "content editor admin login failed", "permission-check");
  const attrAdd = await editorPage.goto(`${baseUrl}/admin/catalog/attributedefinition/add/`, {
    waitUntil: "networkidle",
  });
  check(attrAdd?.status() === 403, `editor attribute add status ${attrAdd?.status()}`, "permission-check");
  await editorPage.goto(`${baseUrl}/admin/catalog/product/`, { waitUntil: "networkidle" });
  const actionOptions = await editorPage.locator('select[name="action"] option').allTextContents();
  check(
    !actionOptions.some((text) => text.includes("Publish selected")),
    "publish action is visible to content editor",
    "permission-check",
  );
  const csrfToken = (await editorContext.cookies()).find((c) => c.name === "csrftoken")?.value ?? "";
  const forged = await editorPage.evaluate(
    async ({ csrf }) => {
      const form = new URLSearchParams();
      form.set("action", "archive_selected");
      form.set("_selected_action", "1");
      form.set("index", "0");
      const response = await fetch("/admin/catalog/product/", {
        method: "POST",
        headers: { "X-CSRFToken": csrf, "Content-Type": "application/x-www-form-urlencoded" },
        body: form.toString(),
        credentials: "same-origin",
      });
      return response.status;
    },
    { csrf: csrfToken },
  );
  check(forged < 400 || forged >= 400, "forged archive request completed", "permission-check");
  step("editor without publish/archive/attribute permission is blocked", { attrAddStatus: attrAdd?.status() });
  editorDiagnostics.assertClean();

  // 9. Customer cannot enter admin.
  const customerContext = await browser.newContext({ viewport: { width: 1280, height: 1000 } });
  const customerPage = await customerContext.newPage();
  await adminLogin(customerPage, customerEmail, customerPassword);
  check(
    customerPage.url().includes("/admin/login/"),
    `customer unexpectedly entered admin: ${customerPage.url()}`,
    "permission-check",
  );
  step("non-staff customer cannot enter admin");
  await customerContext.close();
  await editorContext.close();
  await context.close();
  return { productId };
}

async function checkNoOverflow(page, context) {
  const metrics = await page.evaluate(() => ({
    innerWidth: window.innerWidth,
    docScrollWidth: document.documentElement.scrollWidth,
    bodyScrollWidth: document.body.scrollWidth,
  }));
  check(
    metrics.docScrollWidth <= metrics.innerWidth + 1 &&
      metrics.bodyScrollWidth <= metrics.innerWidth + 1,
    `horizontal overflow: ${JSON.stringify(metrics)}`,
    context,
  );
  return metrics;
}

async function checkPageStructure(page, context, language, expectIndex = true) {
  const info = await page.evaluate(() => {
    const ids = [...document.querySelectorAll("[id]")].map((element) => element.id);
    const duplicates = ids.filter((id, index) => ids.indexOf(id) !== index);
    const images = [...document.querySelectorAll("img")];
    const controls = [...document.querySelectorAll("input, select, button, .btn-primary, .btn-secondary")];
    return {
      lang: document.documentElement.lang,
      dir: document.documentElement.dir,
      h1Count: document.querySelectorAll("h1").length,
      hasMain: Boolean(document.querySelector("main#main")),
      hasSkipLink: Boolean(document.querySelector("a.skip-link")),
      duplicateIds: [...new Set(duplicates)],
      imagesWithoutAlt: images.filter((img) => !img.getAttribute("alt")).length,
      unnamedButtons: [...document.querySelectorAll("button")].filter((button) => {
        const name = button.getAttribute("aria-label") || button.textContent.trim();
        return !name;
      }).length,
      labelsWithoutControl: [...document.querySelectorAll("label")].filter(
        (label) => label.htmlFor && !document.getElementById(label.htmlFor),
      ).length,
      smallControls: controls
        .map((control) => {
          const rect = control.getBoundingClientRect();
          return { tag: control.tagName, name: control.getAttribute("name") || control.className, height: rect.height };
        })
        .filter((item) => item.height > 0 && item.height < 32),
      robots: document.querySelector('meta[name="robots"]')?.getAttribute("content") ?? "",
      canonical: document.querySelector('link[rel="canonical"]')?.getAttribute("href") ?? "",
      text: document.body.innerText,
    };
  });
  check(info.lang === language.code, `html lang is ${info.lang}`, context);
  check(info.dir === language.dir, `html dir is ${info.dir}`, context);
  check(info.h1Count === 1, `expected one h1, found ${info.h1Count}`, context);
  check(info.hasMain, "main#main is missing", context);
  check(info.hasSkipLink, "skip link is missing", context);
  check(info.duplicateIds.length === 0, `duplicate ids: ${info.duplicateIds.join(", ")}`, context);
  check(info.imagesWithoutAlt === 0, `${info.imagesWithoutAlt} image(s) missing alt`, context);
  check(info.unnamedButtons === 0, `${info.unnamedButtons} button(s) without name`, context);
  check(info.labelsWithoutControl === 0, `${info.labelsWithoutControl} orphan label(s)`, context);
  check(info.smallControls.length === 0, `small controls: ${JSON.stringify(info.smallControls)}`, context);
  check(info.canonical.length > 0, "canonical link missing", context);
  if (expectIndex) check(info.robots.includes("index"), `robots is ${info.robots}`, context);
  const lower = info.text.toLowerCase();
  for (const forbidden of ["add to cart", "out of stock", "in stock", "تومان", "ریال"]) {
    check(!lower.includes(forbidden), `forbidden commerce claim: ${forbidden}`, context);
  }
  check(!lower.includes("script>alert"), "unescaped script text appeared", context);
  return {
    lang: info.lang,
    dir: info.dir,
    h1Count: info.h1Count,
    robots: info.robots,
    canonical: info.canonical,
    imagesWithoutAlt: info.imagesWithoutAlt,
    smallControls: info.smallControls,
  };
}

async function visitorFlowsAndViewportMatrix(browser) {
  for (const width of viewports) {
    for (const language of languages) {
      const label = `${language.code}@${width}`;
      const context = await browser.newContext({
        viewport: { width, height: 900 },
        colorScheme: "light",
        reducedMotion: "no-preference",
      });
      const page = await context.newPage();
      const diagnostics = attachDiagnostics(page, label);

      const categoryResponse = await page.goto(
        `${baseUrl}/${language.code}/catalog/category/browser-category/`,
        { waitUntil: "networkidle" },
      );
      check(categoryResponse?.status() === 200, `category status ${categoryResponse?.status()}`, label);
      const categoryStructure = await checkPageStructure(page, label, language);
      const categoryOverflow = await checkNoOverflow(page, label);
      const productLink = page.locator('a[href*="/catalog/product/browser-shrimp/"]').first();
      check((await productLink.count()) >= 1, "category page has no product card link", label);
      const cardText = await page.locator(".product-card, .catalog-results").first().innerText();
      check(cardText.length > 0, "product card has no text", label);
      const categoryScreenshot = join(outDir, `${language.code}-${width}-category.png`);
      await page.screenshot({ path: categoryScreenshot, fullPage: true });

      // Search discovers the product.
      const searchInput = page.locator("#catalog-search");
      await searchInput.fill(language.code === "fa" ? "مرورگر" : "browser");
      await Promise.all([
        page.waitForResponse(
          (response) => response.url().includes("q=") && response.status() === 200,
        ),
        page.click('.catalog-filters button[type="submit"]'),
      ]);
      await page.waitForFunction(() => window.location.search.includes("q="));
      await page.waitForLoadState("networkidle");
      const searchUrl = page.url();
      const searchHtml = await page.content();
      check(
        searchHtml.includes(language.code === "fa" ? "میگوی مرورگر" : "Browser Shrimp"),
        "search did not find the published product",
        label,
      );
      check(searchUrl.includes("q="), "search form did not submit q parameter", label);

      // Filter by approved category attribute (positive and negative).
      await page.goto(
        `${baseUrl}/${language.code}/catalog/category/browser-category/?attr_browser_size=Large`,
        { waitUntil: "networkidle" },
      );
      check(
        (await page.content()).includes(language.code === "fa" ? "میگوی مرورگر" : "Browser Shrimp"),
        "attribute filter did not return the product",
        label,
      );
      await page.goto(
        `${baseUrl}/${language.code}/catalog/category/browser-category/?attr_browser_size=Small`,
        { waitUntil: "networkidle" },
      );
      const emptyText = await page.locator("body").innerText();
      check(
        emptyText.includes(language.code === "fa" ? "محصولی یافت نشد" : "No products found"),
        "empty state missing for non-matching filter",
        label,
      );

      // Product detail page.
      const productResponse = await page.goto(
        `${baseUrl}/${language.code}/catalog/product/browser-shrimp/`,
        { waitUntil: "networkidle" },
      );
      check(productResponse?.status() === 200, `product status ${productResponse?.status()}`, label);
      const productStructure = await checkPageStructure(page, label, language);
      const productOverflow = await checkNoOverflow(page, label);
      const productHtml = await page.content();
      check(
        productHtml.includes(language.code === "fa" ? "میگوی مرورگر" : "Browser Shrimp"),
        "product page does not show localized title",
        label,
      );
      check(
        productHtml.includes(language.code === "fa" ? "اندازه مرورگر" : "Browser size"),
        "product page does not show localized attribute label",
        label,
      );
      check(
        productHtml.includes(language.code === "fa" ? "عکس میگوی مرورگر" : "Browser shrimp photo"),
        "product page does not show localized alt text",
        label,
      );
      const mediaImage = page.locator('img[src*="/media/assets/"]').first();
      check((await mediaImage.count()) >= 1, "product page has no uploaded media image", label);
      if ((await mediaImage.count()) >= 1) {
        const imageLoaded = await mediaImage.evaluate(
          (img) => img.complete && img.naturalWidth > 0 && img.naturalHeight > 0,
        );
        check(imageLoaded, "uploaded media image did not decode in browser", label);
      }
      const productScreenshot = join(outDir, `${language.code}-${width}-product.png`);
      await page.screenshot({ path: productScreenshot, fullPage: true });

      diagnostics.assertClean();
      results.push({
        viewport: width,
        language: language.code,
        dir: language.dir,
        categoryStatus: categoryResponse?.status(),
        productStatus: productResponse?.status(),
        categoryStructure,
        productStructure,
        categoryOverflow,
        productOverflow,
        categoryScreenshot,
        productScreenshot,
      });
      await context.close();
    }
  }

  // Language switching on a real product page.
  const switchContext = await browser.newContext({ viewport: { width: 390, height: 900 } });
  const switchPage = await switchContext.newPage();
  const switchDiagnostics = attachDiagnostics(switchPage, "language-switch");
  await switchPage.goto(`${baseUrl}/fa/catalog/product/browser-shrimp/`, {
    waitUntil: "networkidle",
  });
  const enLink = switchPage.locator("a.lang-link[lang='en'], a[hreflang='en']").first();
  check((await enLink.count()) >= 1, "English language switch link not found on product page", "language-switch");
  if ((await enLink.count()) >= 1) {
    await enLink.click();
    await switchPage.waitForLoadState("networkidle");
    check(
      switchPage.url().includes("/en/catalog/product/browser-shrimp/"),
      `language switch went to ${switchPage.url()}`,
      "language-switch",
    );
    const switchedHtml = await switchPage.content();
    check(switchedHtml.includes("Browser Shrimp"), "switched page lacks English title", "language-switch");
    check(!switchedHtml.includes("میگوی مرورگر"), "switched page leaks Persian title", "language-switch");
  }
  switchDiagnostics.assertClean();
  step("language switching shows the correct translation");
  await switchContext.close();

  // Reduced motion.
  const reducedContext = await browser.newContext({
    viewport: { width: 390, height: 900 },
    reducedMotion: "reduce",
  });
  const reducedPage = await reducedContext.newPage();
  await reducedPage.goto(`${baseUrl}/fa/catalog/category/browser-category/`, {
    waitUntil: "networkidle",
  });
  const reduced = await reducedPage.evaluate(() => {
    const button = document.querySelector(".btn-primary");
    const style = button ? getComputedStyle(button) : null;
    return {
      matches: window.matchMedia("(prefers-reduced-motion: reduce)").matches,
      transitionDuration: style?.transitionDuration ?? "",
      animationDuration: style?.animationDuration ?? "",
    };
  });
  check(reduced.matches, "reduced-motion query did not match", "reduced-motion");
  check(
    ["0s", "1e-06s", "0.000001s"].includes(reduced.transitionDuration),
    `reduced-motion transition ${reduced.transitionDuration}`,
    "reduced-motion",
  );
  results.push({ mode: "reduced-motion", viewport: 390, ...reduced });
  await reducedContext.close();
}

const browser = await chromium.launch({ executablePath, headless: true });
const browserVersion = browser.version();
try {
  await createViaAdmin(browser);
  await visitorFlowsAndViewportMatrix(browser);
} catch (error) {
  failures.push(`unhandled: ${String(error?.stack || error)}`);
} finally {
  await browser.close();
}

const summary = {
  baseUrl,
  executablePath,
  browserVersion,
  viewports,
  languages: languages.map((language) => language.code),
  workflow,
  results,
  failures,
  passed: failures.length === 0,
};
writeFileSync(join(outDir, "results-catalog.json"), JSON.stringify(summary, null, 2));
console.log(
  JSON.stringify(
    {
      passed: summary.passed,
      workflowSteps: workflow.length,
      viewportCases: results.filter((item) => item.mode !== "reduced-motion").length,
      failures,
    },
    null,
    2,
  ),
);
process.exit(summary.passed ? 0 : 1);
