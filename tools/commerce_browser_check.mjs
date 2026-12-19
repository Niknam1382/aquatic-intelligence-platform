// A4 commerce browser E2E verification (real Django + PostgreSQL + Redis + test adapter).
// Uses playwright-core with a locally installed Chromium-based browser.
// Viewport simulation is not physical-device testing.
import { randomUUID } from "node:crypto";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { chromium } from "playwright-core";

const args = process.argv.slice(2);
function argValue(name, fallback) {
  const index = args.indexOf(name);
  return index >= 0 && args[index + 1] ? args[index + 1] : fallback;
}

const baseUrl = argValue("--base-url", "http://127.0.0.1:8012").replace(/\/$/, "");
const outDir = argValue(
  "--out-dir",
  join(process.cwd(), "docs", "reports", "artifacts", "a4-browser"),
);
const seedFile = argValue("--seed-file", join(process.cwd(), "a4-e2e-seed.json"));
const seed = JSON.parse(readFileSync(seedFile, "utf-8"));

const viewports = [320, 360, 375, 390, 430, 768, 1024, 1280, 1440];
const languages = [
  { code: "fa", dir: "rtl", slug: seed.shrimp_fa_slug, lowSlug: seed.low_fa_slug },
  { code: "en", dir: "ltr", slug: seed.shrimp_en_slug, lowSlug: seed.low_en_slug },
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
function attachDiagnostics(page, expected = {}) {
  const statuses = expected.statuses || [];
  const urls = expected.urls || [];
  page.on("console", (message) => {
    if (message.type() !== "error") return;
    const loc = message.location().url || "unknown";
    if (loc.endsWith("/favicon.ico")) return;
    const expectedStatus = statuses.some((s) => message.text().includes(`status of ${s}`));
    if (expectedStatus && urls.some((u) => loc === u)) return;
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
    if (status >= 400 && !url.endsWith("/favicon.ico") && !statuses.includes(status)) {
      if (!urls.some((u) => url.startsWith(u))) {
        diagnostics.badResponses.push(`${status} ${url}`);
      }
    }
  });
}

async function csrfToken(page) {
  const cookies = await page.context().cookies();
  return cookies.find((c) => c.name === "csrftoken")?.value || "";
}

async function requestPost(page, path, fields, { follow = true } = {}) {
  const token = await csrfToken(page);
  const response = await page.context().request.post(`${baseUrl}${path}`, {
    form: { csrfmiddlewaretoken: token, ...fields },
    headers: { "X-CSRFToken": token, Referer: `${baseUrl}${path}` },
    maxRedirects: follow ? 20 : 0,
  });
  return { status: response.status(), url: response.url(), text: await response.text() };
}

async function postForm(page, path, fields, { follow = true } = {}) {
  return requestPost(page, path, fields, { follow });
}

async function adminPost(page, path, fields) {
  return requestPost(page, path, fields, { follow: true });
}

async function loginCustomer(page, email, password, language, nextPath) {
  await page.goto(
    `${baseUrl}/${language}/account/login/?next=${encodeURIComponent(nextPath)}`,
    { waitUntil: "domcontentloaded" },
  );
  await page.fill('input[name="email"]', email);
  await page.fill('input[name="password"]', password);
  await Promise.all([
    page.waitForLoadState("domcontentloaded"),
    page.click('form.commerce-form button[type="submit"]'),
  ]);
}

async function loginAdmin(page, username, password) {
  await page.goto(`${baseUrl}/admin/login/`, { waitUntil: "domcontentloaded" });
  await page.fill('input[name="username"]', username);
  await page.fill('input[name="password"]', password);
  await Promise.all([
    page.waitForLoadState("domcontentloaded"),
    page.click('input[type="submit"], button[type="submit"]'),
  ]);
  check(!page.url().includes("/admin/login/"), "Admin login failed");
}

// Stock pool td order (the ID column is a <th>): product, readiness, on_hand,
// reserved, committed, available, batch, actions. Use 2=on_hand 3=reserved 4=committed.
async function stockCell(page, productId, columnIndex) {
  await page.goto(`${baseUrl}/admin/inventory/stockpool/?q=${productId}`, {
    waitUntil: "domcontentloaded",
  });
  const rows = page.locator("#result_list tbody tr");
  const count = await rows.count();
  check(count === 1, `Expected one stock pool row for ${productId}, found ${count}`);
  if (count === 0) return "";
  return (await rows.first().locator("td").nth(columnIndex).innerText()).trim();
}

const browser = await chromium.launch({ executablePath, headless: true });
const browserVersion = browser.version();
const languageOrders = {};
try {
  // ------------------------------------------------------------ Main flows
  for (const language of languages) {
    const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
    const page = await context.newPage();
    attachDiagnostics(page);
    const lang = language.code;

    await loginCustomer(
      page,
      seed.customer_email,
      seed.customer_password,
      lang,
      `/${lang}/catalog/`,
    );
    check(!page.url().includes("/account/login/"), `[${lang}] customer login failed`);
    // Start each language run with an empty cart.
    await postForm(page, `/${lang}/cart/clear/`, {});
    step(`${lang}: customer login`);

    // Record stock baseline before any cart interaction in this language run.
    const ownerContext = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
    const ownerPage = await ownerContext.newPage();
    attachDiagnostics(ownerPage);
    await loginAdmin(ownerPage, "owner@example.com", seed.owner_password);
    const reservedBefore = await stockCell(ownerPage, seed.shrimp_product, 3);
    const committedBefore = await stockCell(ownerPage, seed.shrimp_product, 4);

    // Open product page.
    const productResp = await page.goto(
      `${baseUrl}/${lang}/catalog/product/${language.slug}/`,
      { waitUntil: "domcontentloaded" },
    );
    check(productResp?.status() === 200, `[${lang}] product page status ${productResp?.status()}`);
    let body = await page.locator("body").innerText();
    check(body.includes("a4-e2e-shrimp"), `[${lang}] product name missing on detail page`);
    check(!/تومان|out of stock|in stock/i.test(body), `[${lang}] unexpected fake claim on product page`);
    step(`${lang}: product detail opened`);

    // Add to cart.
    await page.fill("#product-quantity", "1");
    await Promise.all([
      page.waitForURL(`**/${lang}/cart/`),
      page.getByRole("button", { name: /Add to cart|افزودن به سبد خرید/ }).click(),
    ]);
    body = await page.locator("body").innerText();
    check(body.includes("a4-e2e-shrimp"), `[${lang}] cart line missing after add`);
    step(`${lang}: product added to cart`);

    // Cart must not reserve stock: pool values stay equal to the baseline.
    const reservedDuring = await stockCell(ownerPage, seed.shrimp_product, 3);
    const committedDuring = await stockCell(ownerPage, seed.shrimp_product, 4);
    check(
      reservedDuring === reservedBefore,
      `[${lang}] cart add reserved stock: before=${reservedBefore} during=${reservedDuring}`,
    );
    check(
      committedDuring === committedBefore,
      `[${lang}] cart add committed stock: before=${committedBefore} during=${committedDuring}`,
    );
    step(`${lang}: cart does not reserve stock`, { reservedBefore, committedBefore });

    // Update quantity to 2.
    const shrimpLine = page.locator(`#cart-line-${seed.shrimp_product}`);
    await shrimpLine.locator("input.qty-input").fill("2");
    await Promise.all([
      page.waitForResponse((r) => r.url().includes(`/${lang}/cart/update/`)),
      shrimpLine.locator("form").first().getByRole("button", { name: /Update|به‌روزرسانی/ }).click(),
    ]);
    await page.waitForTimeout(200);
    const qtyValue = await page
      .locator(`#cart-line-${seed.shrimp_product} input.qty-input`)
      .inputValue();
    check(qtyValue === "2", `[${lang}] cart quantity update failed: ${qtyValue}`);
    body = await page.locator("body").innerText();
    check(body.includes("240,000"), `[${lang}] cart subtotal not shown in Rial: ${body.slice(0, 200)}`);
    check(!/تومان/.test(body), `[${lang}] cart shows Toman`);
    step(`${lang}: cart quantity updated and Rial totals shown`);

    // Proceed to checkout.
    await page.locator("a.cart-checkout-link").click();
    await page.waitForURL(`**/${lang}/checkout/`);
    const submissionKey = await page.locator('input[name="submission_key"]').inputValue();
    check(Boolean(submissionKey), `[${lang}] checkout submission key missing`);
    body = await page.locator("body").innerText();
    check(body.includes("240,000"), `[${lang}] checkout total missing`);
    step(`${lang}: checkout page reviewed`, { submissionKey });

    // Submit checkout.
    await Promise.all([
      page.waitForURL(new RegExp(`/${lang}/orders/[0-9a-f-]+/$`)),
      page.getByRole("button", { name: /Place order|ثبت سفارش/ }).click(),
    ]);
    const orderUrl = page.url();
    const orderRef = orderUrl.match(/\/orders\/([0-9a-f-]+)\//)?.[1];
    check(Boolean(orderRef), `[${lang}] order reference not found in URL ${orderUrl}`);
    languageOrders[lang] = orderUrl;
    body = await page.locator("body").innerText();
    check((await page.locator('[data-status="financial"]').innerText()).trim() === "unpaid", `[${lang}] order not unpaid`);
    check((await page.locator('[data-status="stock"]').innerText()).trim() === "reserved", `[${lang}] order not reserved`);
    check(body.includes("240,000"), `[${lang}] order total missing`);
    check(body.includes("a4-e2e-shrimp"), `[${lang}] order line snapshot missing`);
    step(`${lang}: order created with reserved stock and frozen snapshot`, { orderRef });

    // Duplicate checkout submission returns the same order.
    const duplicateSubmit = await postForm(page, `/${lang}/checkout/`, {
      submission_key: submissionKey,
    });
    check(
      duplicateSubmit.status === 200 && duplicateSubmit.url.includes(`/${orderRef}/`),
      `[${lang}] duplicate checkout did not return the same order: ${duplicateSubmit.status} ${duplicateSubmit.url}`,
    );
    step(`${lang}: duplicate checkout submission returned same order`);

    // Reservation must exist now (delta of 2 over the baseline).
    const reservedAfter = await stockCell(ownerPage, seed.shrimp_product, 3);
    const expectedReserved = String(Number(reservedBefore) + 2);
    check(
      reservedAfter === expectedReserved,
      `[${lang}] stock reserved expected ${expectedReserved}, got ${reservedAfter}`,
    );
    step(`${lang}: stock reserved after checkout`, { reservedAfter });

    // Initiate payment through the test adapter page.
    await Promise.all([
      page.waitForURL("**/payments/test-gateway/**"),
      page.getByRole("button", { name: /Pay now|پرداخت اکنون/ }).click(),
    ]);
    body = await page.locator("body").innerText();
    check(
      body.includes("Test payment adapter") || body.includes("آداپتور پرداخت آزمایشی"),
      `[${lang}] test adapter page not identified`,
    );
    const okHref = await page.locator("a.btn-primary").first().getAttribute("href");
    check(Boolean(okHref && okHref.includes("/payments/callback/test/")), `[${lang}] OK callback link missing`);
    const intentId = okHref?.match(/\/payments\/callback\/test\/([0-9a-f-]+)\//)?.[1];
    check(Boolean(intentId), `[${lang}] intent id not derived from callback link`);
    step(`${lang}: test payment initiated`, { intentId });

    // Forged callback must not mark the order paid.
    const forged = await page.request.get(
      `${baseUrl}/payments/callback/test/${intentId}/?Authority=FORGED&Status=OK`,
      { maxRedirects: 0 },
    );
    check(forged.status() === 302, `[${lang}] forged callback status ${forged.status()}`);
    await page.goto(orderUrl, { waitUntil: "domcontentloaded" });
    check(
      (await page.locator('[data-status="financial"]').innerText()).trim() === "unpaid",
      `[${lang}] forged callback changed financial status`,
    );
    step(`${lang}: forged callback did not capture payment`);

    // Invalid callback for unknown intent is safe.
    const invalid = await page.request.get(
      `${baseUrl}/payments/callback/test/${randomUUID()}/?Authority=X&Status=OK`,
      { maxRedirects: 0 },
    );
    check(invalid.status() === 302, `[${lang}] invalid callback status ${invalid.status()}`);

    // Valid test-adapter callback triggers server verification and capture.
    await page.goto(`${baseUrl}${okHref}`, { waitUntil: "domcontentloaded" });
    await page.waitForURL(new RegExp(`/${lang}/orders/${orderRef}/`));
    body = await page.locator("body").innerText();
    check((await page.locator('[data-status="financial"]').innerText()).trim() === "paid", `[${lang}] order not paid after verified callback`);
    check((await page.locator('[data-status="stock"]').innerText()).trim() === "committed", `[${lang}] stock not committed after verified payment`);
    check(!body.includes("needs_stock_resolution"), `[${lang}] unexpected stock resolution state`);
    step(`${lang}: verified capture recorded and stock committed separately`);

    // Duplicate callback is idempotent.
    await page.request.get(`${baseUrl}${okHref}`, { maxRedirects: 0 });
    await page.goto(orderUrl, { waitUntil: "domcontentloaded" });
    check((await page.locator('[data-status="financial"]').innerText()).trim() === "paid", `[${lang}] duplicate callback changed state`);
    check((await page.locator('[data-status="stock"]').innerText()).trim() === "committed", `[${lang}] duplicate callback changed stock state`);
    step(`${lang}: duplicate callback idempotent`);

    // Order history list and detail.
    await page.goto(`${baseUrl}/${lang}/orders/`, { waitUntil: "domcontentloaded" });
    body = await page.locator("body").innerText();
    check(body.includes(orderRef), `[${lang}] order missing from order history`);
    step(`${lang}: order history shows order`);

    // Archived product is not reachable.
    const archivedResp = await page.request.get(
      `${baseUrl}/${lang}/catalog/product/${seed.archived_fa_slug}/`,
      { maxRedirects: 0 },
    );
    check([404, 301].includes(archivedResp.status()), `[${lang}] archived product status ${archivedResp.status()}`);

    // Invalid product and invalid quantity.
    const invalidProduct = await postForm(page, `/${lang}/cart/add/`, {
      product_id: randomUUID(),
      quantity: "1",
    }, { follow: false });
    check(invalidProduct.status === 302, `[${lang}] invalid product status ${invalidProduct.status}`);
    await page.goto(`${baseUrl}/${lang}/cart/`, { waitUntil: "domcontentloaded" });
    body = await page.locator("body").innerText();
    check(/not available|در دسترس نیست/i.test(body), `[${lang}] invalid product message missing`);
    const invalidQty = await postForm(page, `/${lang}/cart/add/`, {
      product_id: seed.shrimp_product,
      quantity: "999",
    }, { follow: false });
    check(invalidQty.status === 302, `[${lang}] invalid quantity status ${invalidQty.status}`);
    await page.goto(`${baseUrl}/${lang}/cart/`, { waitUntil: "domcontentloaded" });
    body = await page.locator("body").innerText();
    check(/Quantity/i.test(body), `[${lang}] invalid quantity message missing: ${body.slice(0, 160)}`);
    step(`${lang}: invalid product and quantity rejected`);

    // Conflicting idempotency key reuse with a different cart payload.
    await page.goto(`${baseUrl}/${lang}/catalog/product/${language.slug}/`, { waitUntil: "domcontentloaded" });
    await page.fill("#product-quantity", "1");
    await Promise.all([
      page.waitForURL(`**/${lang}/cart/`),
      page.getByRole("button", { name: /Add to cart|افزودن به سبد خرید/ }).click(),
    ]);
    await page.goto(`${baseUrl}/${lang}/checkout/`, { waitUntil: "domcontentloaded" });
    const conflictKey = await page.locator('input[name="submission_key"]').inputValue();
    const firstUse = await postForm(page, `/${lang}/checkout/`, { submission_key: conflictKey });
    check(firstUse.status === 200 && /\/orders\/[0-9a-f-]+\//.test(firstUse.url), `[${lang}] key first use failed: ${firstUse.status}`);
    // Add more of another product to change the logical cart payload.
    await page.goto(`${baseUrl}/${lang}/catalog/product/${language.lowSlug}/`, { waitUntil: "domcontentloaded" });
    await page.fill("#product-quantity", "1");
    await Promise.all([
      page.waitForURL(`**/${lang}/cart/`),
      page.getByRole("button", { name: /Add to cart|افزودن به سبد خرید/ }).click(),
    ]);
    const conflict = await postForm(page, `/${lang}/checkout/`, { submission_key: conflictKey });
    check(conflict.status === 400, `[${lang}] conflicting key status ${conflict.status}`);
    check(
      /already used with a different request|different request/i.test(conflict.text),
      `[${lang}] conflicting key message missing`,
    );
    step(`${lang}: conflicting idempotency key rejected`);
    await context.close();
    await ownerContext.close();
  }

  // ------------------------------------------------------ Unauthorized access
  {
    const ctx2 = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
    const p2 = await ctx2.newPage();
    attachDiagnostics(p2, { statuses: [404], urls: [languageOrders.fa] });
    await loginCustomer(p2, seed.customer2_email, seed.customer2_password, "fa", "/fa/orders/");
    const resp = await p2.goto(languageOrders.fa, { waitUntil: "domcontentloaded" });
    check(resp?.status() === 404, `[auth] other customer order status ${resp?.status()}`);
    step("other customer blocked from order detail (404)");
    await ctx2.close();
  }

  // --------------------------------------- Stock shortfall after capture flow
  {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
    const page = await ctx.newPage();
    attachDiagnostics(page);
    await loginCustomer(page, seed.customer_email, seed.customer_password, "fa", "/fa/catalog/");
    await postForm(page, "/fa/cart/clear/", {});
    await page.goto(`${baseUrl}/fa/catalog/product/${seed.low_fa_slug}/`, { waitUntil: "domcontentloaded" });
    await page.fill("#product-quantity", "1");
    await Promise.all([
      page.waitForURL("**/fa/cart/"),
      page.getByRole("button", { name: /Add to cart|افزودن به سبد خرید/ }).click(),
    ]);
    await page.goto(`${baseUrl}/fa/checkout/`, { waitUntil: "domcontentloaded" });
    await Promise.all([
      page.waitForURL(/\/fa\/orders\/[0-9a-f-]+\/$/),
      page.getByRole("button", { name: /Place order|ثبت سفارش/ }).click(),
    ]);
    const orderUrl = page.url();
    const orderRef = orderUrl.match(/\/orders\/([0-9a-f-]+)\//)?.[1];
    await Promise.all([
      page.waitForURL("**/payments/test-gateway/**"),
      page.getByRole("button", { name: /Pay now|پرداخت اکنون/ }).click(),
    ]);
    const okHref = await page.locator("a.btn-primary").first().getAttribute("href");

    const ownerCtx = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
    const ownerPage = await ownerCtx.newPage();
    attachDiagnostics(ownerPage);
    await loginAdmin(ownerPage, "owner@example.com", seed.owner_password);
    await ownerPage.goto(
      `${baseUrl}/admin/inventory/stockreservationgroup/?q=${orderRef}`,
      { waitUntil: "domcontentloaded" },
    );
    const groupHref = await ownerPage
      .locator('a[href*="/admin/inventory/stockreservationgroup/"][href*="/change/"]')
      .first()
      .getAttribute("href");
    check(Boolean(groupHref), "shortfall: reservation group link not found");
    const groupId = groupHref?.match(/stockreservationgroup\/(\d+)\/change\//)?.[1];
    check(Boolean(groupId), `shortfall: group id not derived from ${groupHref}`);
    const release = await adminPost(
      ownerPage,
      `/admin/inventory/stockreservationgroup/${groupId}/release/`,
      { reason: "e2e forced expiry before capture" },
    );
    check(release.status === 200 && release.url.includes(`/stockreservationgroup/${groupId}/change/`), `shortfall: release status ${release.status} ${release.url}`);

    await page.goto(`${baseUrl}${okHref}`, { waitUntil: "domcontentloaded" });
    await page.waitForURL(new RegExp(`/fa/orders/${orderRef}/`));
    const body = await page.locator("body").innerText();
    check((await page.locator('[data-status="financial"]').innerText()).trim() === "paid", "shortfall: order not financially paid after capture");
    check((await page.locator('[data-status="stock"]').innerText()).trim() === "needs_stock_resolution", "shortfall: order stock status not needs_stock_resolution");
    check(/needs_stock_resolution/.test(body), "shortfall: resolution status not visible");
    check(/stock commitment needs staff resolution|تأیید موجودی به بررسی کارکنان نیاز دارد/.test(body), "shortfall: staff resolution message missing");
    step("stock commitment shortfall preserved verified capture and moved order to needs_stock_resolution");
    await ownerCtx.close();
    await ctx.close();
  }

  // ------------------------------------------------- RTL/LTR viewport matrix
  for (const language of languages) {
    const lang = language.code;
    const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
    const page = await context.newPage();
    attachDiagnostics(page, { statuses: [404] });
    await loginCustomer(page, seed.customer_email, seed.customer_password, lang, `/${lang}/catalog/`);
    const targets = [
      { name: "product", path: `/${lang}/catalog/product/${language.slug}/` },
      { name: "cart", path: `/${lang}/cart/` },
      { name: "checkout", path: `/${lang}/checkout/` },
      { name: "orders", path: `/${lang}/orders/` },
      { name: "order-detail", path: new URL(languageOrders[lang]).pathname },
    ];
    for (const width of viewports) {
      for (const target of targets) {
        await page.setViewportSize({ width, height: 900 });
        const errorsBefore = diagnostics.consoleErrors.length;
        const response = await page.goto(`${baseUrl}${target.path}`, { waitUntil: "domcontentloaded" });
        const info = await page.evaluate(() => ({
          lang: document.documentElement.lang,
          dir: document.documentElement.dir,
          overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
        }));
        const ok =
          response?.status() === 200 &&
          info.lang === lang &&
          info.dir === language.dir &&
          info.overflow <= 1 &&
          diagnostics.consoleErrors.length === errorsBefore;
        check(response?.status() === 200, `${target.name} ${lang}@${width}: status ${response?.status()}`);
        check(info.lang === lang, `${target.name} ${lang}@${width}: lang ${info.lang}`);
        check(info.dir === language.dir, `${target.name} ${lang}@${width}: dir ${info.dir}`);
        check(info.overflow <= 1, `${target.name} ${lang}@${width}: overflow ${info.overflow}`);
        check(diagnostics.consoleErrors.length === errorsBefore, `${target.name} ${lang}@${width}: console errors`);
        const shot = join(outDir, `${target.name}-${lang}-${width}.png`);
        await page.screenshot({ path: shot, fullPage: false });
        viewportResults.push({
          page: target.name,
          language: lang,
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
    }
    await context.close();
  }

  // Reduced motion check.
  {
    const ctx = await browser.newContext({ viewport: { width: 390, height: 900 }, reducedMotion: "reduce" });
    const page = await ctx.newPage();
    await page.goto(`${baseUrl}/fa/`, { waitUntil: "domcontentloaded" });
    const reduced = await page.evaluate(() => {
      const button = document.querySelector(".btn-primary");
      const style = button ? getComputedStyle(button) : null;
      return {
        matches: window.matchMedia("(prefers-reduced-motion: reduce)").matches,
        transitionDuration: style?.transitionDuration ?? "",
      };
    });
    check(reduced.matches, "reduced motion media query did not match");
    check(
      ["1e-06s", "0.000001s", "0s"].includes(reduced.transitionDuration),
      `reduced motion transition duration ${reduced.transitionDuration}`,
    );
    await ctx.close();
  }

  // Keyboard skip-link focus on product page.
  {
    const ctx = await browser.newContext({ viewport: { width: 1024, height: 900 } });
    const page = await ctx.newPage();
    await page.goto(`${baseUrl}/fa/catalog/product/${seed.shrimp_fa_slug}/`, { waitUntil: "domcontentloaded" });
    await page.keyboard.press("Tab");
    const focused = await page.evaluate(() => document.activeElement?.className || "");
    check(focused.includes("skip-link"), `first Tab focused ${focused}`);
    await ctx.close();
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
writeFileSync(join(outDir, "results-commerce.json"), JSON.stringify(result, null, 2));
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
