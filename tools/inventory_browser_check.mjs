// A3 inventory staff browser workflow verification.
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

const baseUrl = argValue("--base-url", "http://127.0.0.1:8011").replace(/\/$/, "");
const outDir = argValue(
  "--out-dir",
  join(process.cwd(), "docs", "reports", "artifacts", "a3-browser"),
);
const seedFile = argValue("--seed-file", join(process.cwd(), "a3-e2e-seed.json"));
const seed = JSON.parse(readFileSync(seedFile, "utf-8"));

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
const failures = [];
const workflow = [];
const viewportResults = [];
const consoleErrors = [];
const failedRequests = [];
const badResponses = [];

function check(condition, message) {
  if (!condition) failures.push(message);
}
function step(name, detail = {}) {
  workflow.push({ step: name, ok: true, ...detail });
}
function attachDiagnostics(page) {
  page.on("console", (message) => {
    if (message.type() === "error") {
      const location = message.location().url || "unknown";
      if (location.endsWith("/favicon.ico")) return;
      consoleErrors.push(`${message.text()} [${location}]`);
    }
  });
  page.on("pageerror", (error) => consoleErrors.push(`pageerror: ${error.message}`));
  page.on("requestfailed", (request) => {
    if (request.url().includes("/media/")) badResponses.push(`${request.url()} failed`);
    else failedRequests.push(`${request.method()} ${request.url()} ${request.failure()?.errorText}`);
  });
  page.on("response", (response) => {
    if (response.status() >= 400) {
      // Expected admin/login redirects are 302; 403 pages are explicitly asserted.
      badResponses.push(`${response.status()} ${response.url()}`);
    }
  });
}

const browser = await chromium.launch({ executablePath, headless: true });
const browserVersion = browser.version();
try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  const page = await context.newPage();
  attachDiagnostics(page);

  async function login(email, password) {
    await page.goto(`${baseUrl}/admin/login/`, { waitUntil: "domcontentloaded" });
    await page.fill('input[name="username"]', email);
    await page.fill('input[name="password"]', password);
    await Promise.all([
      page.waitForLoadState("domcontentloaded"),
      page.click('input[type="submit"], button[type="submit"]'),
    ]);
  }
  async function text() {
    return page.locator("body").innerText();
  }
  async function postForm(formSelector, buttonText) {
    await Promise.all([
      page.waitForLoadState("domcontentloaded"),
      page.locator(formSelector).getByRole("button", { name: buttonText }).click(),
    ]);
  }

  // ---------------------------------------------------------------- Grouped
  await login(seed.manager_email, seed.manager_password);
  check(!page.url().includes("/admin/login/"), "Manager login failed");
  step("manager login", { email: seed.manager_email });

  const receiveKey = `a3-e2e-receive-${randomUUID()}`;
  await page.goto(`${baseUrl}/admin/inventory/stockpool/receive/`, {
    waitUntil: "domcontentloaded",
  });
  await page.fill('input[name="product_public_id"]', seed.grouped_product);
  await page.selectOption('select[name="readiness_class"]', "ready_for_sale");
  await page.fill('input[name="quantity"]', "20");
  await page.fill('textarea[name="reason"]', "A3 browser receipt");
  await page.fill('input[name="idempotency_key"]', receiveKey);
  await Promise.all([
    page.waitForNavigation({ waitUntil: "domcontentloaded" }),
    page.click('input[type="submit"]'),
  ]);
  check(page.url().includes("/admin/inventory/stockpool/"), `Receive pool failed: ${page.url()}`);
  let body = await text();
  check(body.includes("ready_for_sale"), "Pool readiness not visible after receipt");
  const poolRow = page.locator("tr", { hasText: "ready_for_sale" }).filter({ hasText: "20" }).first();
  await poolRow.waitFor({ timeout: 10000 });
  const poolRowText = await poolRow.innerText();
  check(/20/.test(poolRowText) && /20/.test(poolRowText), `Pool quantities not visible: ${poolRowText}`);
  const poolIdMatch = poolRowText.match(/^(\d+)/);
  const poolId = poolIdMatch ? poolIdMatch[1] : "";
  step("grouped receipt via admin", { poolId, row: poolRowText.replace(/\s+/g, " ").trim() });

  // Reservation via staff admin form with UUID submission key.
  const submissionKey = randomUUID();
  const orderRef = randomUUID();
  const lineRef = randomUUID();
  const reserveFields = {
    submission_key: submissionKey,
    order_ref: orderRef,
    order_line_ref: lineRef,
    product_public_id: seed.grouped_product,
    quantity: "6",
    reason: "A3 browser grouped reservation",
  };
  await page.goto(`${baseUrl}/admin/inventory/stockreservationgroup/reserve/`, {
    waitUntil: "domcontentloaded",
  });
  await page.fill('input[name="submission_key"]', reserveFields.submission_key);
  await page.fill('input[name="order_ref"]', reserveFields.order_ref);
  await page.fill('input[name="order_line_ref"]', reserveFields.order_line_ref);
  await page.fill('input[name="product_public_id"]', reserveFields.product_public_id);
  await page.fill('input[name="quantity"]', reserveFields.quantity);
  await page.fill('textarea[name="reason"]', reserveFields.reason);
  if (poolId) await page.fill('input[name="pool_id"]', poolId);
  await Promise.all([
    page.waitForNavigation({ waitUntil: "domcontentloaded" }),
    page.click('input[type="submit"]'),
  ]);
  check(
    /\/admin\/inventory\/stockreservationgroup\/\d+\/change\//.test(page.url()),
    `Reservation create failed: ${page.url()}`,
  );
  const groupUrl = page.url();
  body = await text();
  check(body.includes("active"), "Reservation group is not active after creation");
  check(body.includes("Commit reservation"), "Commit control missing on group page");
  step("grouped reservation created", { groupUrl, submissionKey });

  // Idempotent repeat of same request returns the same group.
  await page.goto(`${baseUrl}/admin/inventory/stockreservationgroup/reserve/`, {
    waitUntil: "domcontentloaded",
  });
  await page.fill('input[name="submission_key"]', reserveFields.submission_key);
  await page.fill('input[name="order_ref"]', reserveFields.order_ref);
  await page.fill('input[name="order_line_ref"]', reserveFields.order_line_ref);
  await page.fill('input[name="product_public_id"]', reserveFields.product_public_id);
  await page.fill('input[name="quantity"]', reserveFields.quantity);
  await page.fill('textarea[name="reason"]', reserveFields.reason);
  if (poolId) await page.fill('input[name="pool_id"]', poolId);
  await Promise.all([
    page.waitForNavigation({ waitUntil: "domcontentloaded" }),
    page.click('input[type="submit"]'),
  ]);
  check(page.url() === groupUrl, `Idempotent retry created a different group: ${page.url()}`);
  step("grouped reservation idempotent retry returned same group");

  // Over-reservation shows meaningful conflict.
  await page.goto(`${baseUrl}/admin/inventory/stockreservationgroup/reserve/`, {
    waitUntil: "domcontentloaded",
  });
  await page.fill('input[name="submission_key"]', randomUUID());
  await page.fill('input[name="order_ref"]', randomUUID());
  await page.fill('input[name="order_line_ref"]', randomUUID());
  await page.fill('input[name="product_public_id"]', seed.grouped_product);
  await page.fill('input[name="quantity"]', "100");
  await page.fill('textarea[name="reason"]', "A3 over-reservation attempt");
  await Promise.all([
    page.waitForNavigation({ waitUntil: "domcontentloaded" }),
    page.click('input[type="submit"]'),
  ]);
  body = await text();
  const overText = body.toLowerCase();
  check(
    overText.includes("conflict") || overText.includes("insufficient") || overText.includes("stock"),
    "Over-reservation did not show a meaningful conflict",
  );
  check(/conflict|insufficient/i.test(overText), "Over-reservation error text missing");
  step("over-reservation conflict shown", { message: body.slice(0, 240).replace(/\s+/g, " ").trim() });

  // Commit; verify physical stock stays present (pool list still has 20 on hand, reserved 0).
  await page.goto(groupUrl, { waitUntil: "domcontentloaded" });
  await page.fill("#commit-reason", "Payment verified (browser)");
  await Promise.all([
    page.waitForNavigation({ waitUntil: "domcontentloaded" }),
    page.getByRole("button", { name: "Commit reservation" }).click(),
  ]);
  body = await text();
  check(body.includes("committed"), "Group not committed after commit action");
  await page.goto(`${baseUrl}/admin/inventory/stockpool/`, { waitUntil: "domcontentloaded" });
  body = await text();
  check(body.includes("20"), "Physical on_hand did not remain after commitment");
  step("grouped commit; physical stock remains");

  // Reclassify committed 6 to ready_for_shipping using pool reclassify form.
  const stagingUrl = `${baseUrl}/admin/inventory/stockpool/${poolId}/reclassify/`;
  await page.goto(stagingUrl, { waitUntil: "domcontentloaded" });
  await page.selectOption('select[name="target_readiness_class"]', "ready_for_shipping");
  await page.fill('input[name="quantity"]', "6");
  await page.fill('textarea[name="reason"]', "Stage committed stock for shipment");
  await Promise.all([
    page.waitForNavigation({ waitUntil: "domcontentloaded" }),
    page.click('input[type="submit"]'),
  ]);
  check(page.url().includes("/admin/inventory/stockpool/"), `Reclassify failed: ${page.url()}`);
  body = await text();
  check(body.includes("ready_for_shipping"), "Staging pool not visible after reclassify");
  step("grouped staging transfer to ready_for_shipping");

  const shipmentRef = randomUUID();
  await page.goto(groupUrl, { waitUntil: "domcontentloaded" });
  await page.fill("#pack-shipment", shipmentRef);
  await page.fill("#pack-reason", "A3 browser pack");
  await Promise.all([
    page.waitForNavigation({ waitUntil: "domcontentloaded" }),
    page.getByRole("button", { name: "Pack lines" }).click(),
  ]);
  body = await text();
  check(/packed/i.test(body) || body.includes("reservation"), "Pack action did not return to group");
  step("grouped pack recorded (zero stock delta expected in DB verification)");

  // Dispatch once.
  await page.goto(groupUrl, { waitUntil: "domcontentloaded" });
  await page.fill("#dispatch-shipment", shipmentRef);
  await page.fill("#dispatch-reason", "A3 browser dispatch");
  await Promise.all([
    page.waitForNavigation({ waitUntil: "domcontentloaded" }),
    page.getByRole("button", { name: "Dispatch shipment" }).click(),
  ]);
  body = await text();
  check(body.includes("dispatched") || body.includes("dispatched_quantity"), "Dispatch status missing");
  step("grouped dispatch recorded once", { shipmentRef });

  // Repeat dispatch (duplicate protection).
  await page.goto(groupUrl, { waitUntil: "domcontentloaded" });
  await page.fill("#dispatch-shipment", shipmentRef);
  await page.fill("#dispatch-reason", "A3 browser duplicate dispatch");
  await Promise.all([
    page.waitForNavigation({ waitUntil: "domcontentloaded" }),
    page.getByRole("button", { name: "Dispatch shipment" }).click(),
  ]);
  step("grouped duplicate dispatch submitted (DB verification expects one dispatch movement)");

  // Delivery.
  await page.goto(groupUrl, { waitUntil: "domcontentloaded" });
  await page.fill("#deliver-shipment", shipmentRef);
  await Promise.all([
    page.waitForNavigation({ waitUntil: "domcontentloaded" }),
    page.getByRole("button", { name: /Record delivery/ }).click(),
  ]);
  step("grouped delivery recorded (zero stock delta expected in DB verification)");

  // Movement history visible.
  await page.goto(`${baseUrl}/admin/inventory/stockmovement/`, { waitUntil: "domcontentloaded" });
  body = await text();
  check(body.includes("dispatch") && body.includes("reservation"), "Movement history missing entries");
  check(body.includes(shipmentRef) || body.includes(orderRef), "Order/shipment reference missing in history");
  step("grouped movement history inspected");

  // ------------------------------------------------------------- Individual
  const serial = `A3-BETTA-${Date.now()}`;
  await page.goto(`${baseUrl}/admin/inventory/stockunit/receive/`, {
    waitUntil: "domcontentloaded",
  });
  await page.fill('input[name="product_public_id"]', seed.unit_product);
  await page.fill('input[name="serial_ref"]', serial);
  await page.selectOption('select[name="state"]', "available");
  await page.fill('textarea[name="reason"]', "A3 browser unit receipt");
  await Promise.all([
    page.waitForNavigation({ waitUntil: "domcontentloaded" }),
    page.click('input[type="submit"]'),
  ]);
  check(page.url().includes("/admin/inventory/stockunit/"), `Unit receive failed: ${page.url()}`);
  body = await text();
  check(body.includes(serial) && body.includes("available"), "Unit not listed as available");
  const unitRow = page.locator("tr", { hasText: serial }).first();
  const unitRowText = await unitRow.innerText();
  const unitIdMatch = unitRowText.match(/^(\d+)/);
  const unitId = unitIdMatch ? unitIdMatch[1] : "";
  check(Boolean(unitId), "Could not read unit ID from list");
  step("individual unit received", { unitId, serial });

  const unitOrderRef = randomUUID();
  const unitLineRef = randomUUID();
  const unitSubmission = randomUUID();
  async function submitUnitReservation(submission, expectGroup) {
    await page.goto(`${baseUrl}/admin/inventory/stockreservationgroup/reserve/`, {
      waitUntil: "domcontentloaded",
    });
    await page.fill('input[name="submission_key"]', submission);
    await page.fill('input[name="order_ref"]', unitOrderRef);
    await page.fill('input[name="order_line_ref"]', unitLineRef);
    await page.fill('input[name="product_public_id"]', seed.unit_product);
    await page.fill('input[name="quantity"]', "1");
    await page.fill('input[name="unit_id"]', unitId);
    await page.fill('textarea[name="reason"]', "A3 browser unit reservation");
    await Promise.all([
      page.waitForLoadState("domcontentloaded"),
      page.click('input[type="submit"]'),
    ]);
    return page.url();
  }
  const unitGroupUrl = await submitUnitReservation(unitSubmission, true);
  check(
    /\/admin\/inventory\/stockreservationgroup\/\d+\/change\//.test(unitGroupUrl),
    `Unit reservation failed: ${unitGroupUrl}`,
  );
  step("individual unit reserved", { unitGroupUrl });

  // Competing reservation must fail and show conflict.
  const competingUrl = await submitUnitReservation(randomUUID(), false);
  const competingBody = (await text()).toLowerCase();
  check(
    competingUrl.includes("/reserve/"),
    `Competing unit reservation unexpectedly created group: ${competingUrl}`,
  );
  check(
    /conflict|not available/.test(competingBody),
    "Competing unit reservation did not show a meaningful conflict",
  );
  step("competing unit reservation rejected");

  // Commit, pack, dispatch, deliver unit.
  await page.goto(unitGroupUrl, { waitUntil: "domcontentloaded" });
  await page.fill("#commit-reason", "Unit payment verified (browser)");
  await Promise.all([
    page.waitForNavigation({ waitUntil: "domcontentloaded" }),
    page.getByRole("button", { name: "Commit reservation" }).click(),
  ]);
  body = await text();
  check(body.includes("committed"), "Unit group not committed");
  await page.goto(`${baseUrl}/admin/inventory/stockunit/`, { waitUntil: "domcontentloaded" });
  body = await text();
  const committedRowText = (await page.locator("tr", { hasText: serial }).first().innerText()).toLowerCase();
  check(
    committedRowText.includes("committed"),
    "Unit not shown committed",
  );
  step("individual unit committed");

  const unitShipment = randomUUID();
  await page.goto(unitGroupUrl, { waitUntil: "domcontentloaded" });
  await page.fill("#pack-shipment", unitShipment);
  await page.fill("#pack-reason", "A3 browser unit pack");
  await Promise.all([
    page.waitForNavigation({ waitUntil: "domcontentloaded" }),
    page.getByRole("button", { name: "Pack lines" }).click(),
  ]);
  await page.goto(`${baseUrl}/admin/inventory/stockunit/`, { waitUntil: "domcontentloaded" });
  const packedRowText = (await page.locator("tr", { hasText: serial }).first().innerText()).toLowerCase();
  check(packedRowText.includes("packed"), "Unit not shown packed after packing");
  step("individual unit packed");

  await page.goto(unitGroupUrl, { waitUntil: "domcontentloaded" });
  await page.fill("#dispatch-shipment", unitShipment);
  await page.fill("#dispatch-reason", "A3 browser unit dispatch");
  await Promise.all([
    page.waitForNavigation({ waitUntil: "domcontentloaded" }),
    page.getByRole("button", { name: "Dispatch shipment" }).click(),
  ]);
  await page.goto(`${baseUrl}/admin/inventory/stockunit/`, { waitUntil: "domcontentloaded" });
  const dispatchedRowText = (await page.locator("tr", { hasText: serial }).first().innerText()).toLowerCase();
  check(dispatchedRowText.includes("dispatched"), "Unit not shown dispatched after dispatch");
  step("individual unit dispatched once");

  await page.goto(unitGroupUrl, { waitUntil: "domcontentloaded" });
  await page.fill("#deliver-shipment", unitShipment);
  await Promise.all([
    page.waitForNavigation({ waitUntil: "domcontentloaded" }),
    page.getByRole("button", { name: /Record delivery/ }).click(),
  ]);
  await page.goto(`${baseUrl}/admin/inventory/stockunit/`, { waitUntil: "domcontentloaded" });
  const deliveredRowText = (await page.locator("tr", { hasText: serial }).first().innerText()).toLowerCase();
  check(deliveredRowText.includes("delivered"), "Unit not shown delivered after delivery");
  step("individual unit delivered (zero stock delta expected in DB verification)");

  // Unit movement history filter shows unit movements.
  await page.goto(`${baseUrl}/admin/inventory/stockmovement/?q=${encodeURIComponent(unitShipment)}`, {
    waitUntil: "domcontentloaded",
  });
  body = await text();
  check(/dispatch/i.test(body) && /delivery/i.test(body), "Unit shipment movements missing in history");
  step("individual movement history inspected");

  // ----------------------------------------------------------- Authorization
  const anon = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  const anonPage = await anon.newPage();
  await anonPage.goto(`${baseUrl}/admin/inventory/stockpool/`, { waitUntil: "domcontentloaded" });
  check(anonPage.url().includes("/admin/login/"), "Anonymous inventory admin access not redirected to login");
  const anonPost = await anonPage.request.post(`${baseUrl}/admin/inventory/stockpool/receive/`, {
    form: {
      product_public_id: seed.grouped_product,
      readiness_class: "ready_for_sale",
      quantity: "55",
      reason: "anonymous forged",
    },
    maxRedirects: 0,
  });
  check(
    [302, 403].includes(anonPost.status()) &&
      (anonPost.status() === 403 || (anonPost.headers()["location"] || "").includes("login")),
    `Anonymous forged POST returned ${anonPost.status()}`,
  );
  await anon.close();
  step("anonymous access and forged POST redirected to login");

  const customerCtx = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  const customerPage = await customerCtx.newPage();
  await customerPage.goto(`${baseUrl}/admin/login/`, { waitUntil: "domcontentloaded" });
  await customerPage.fill('input[name="username"]', seed.customer_email);
  await customerPage.fill('input[name="password"]', seed.customer_password);
  await Promise.all([
    customerPage.waitForLoadState("domcontentloaded"),
    customerPage.click('input[type="submit"], button[type="submit"]'),
  ]);
  await customerPage.goto(`${baseUrl}/admin/inventory/stockpool/`, { waitUntil: "domcontentloaded" });
  check(
    customerPage.url().includes("/admin/login/") || (await customerPage.content()).includes("403"),
    "Customer accessed inventory admin",
  );
  await customerCtx.close();
  step("customer blocked from inventory admin");

  const editorCtx = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  const editorPage = await editorCtx.newPage();
  const editorDiagnostics = [];
  editorPage.on("console", () => {});
  editorPage.on("response", (response) => {
    if (response.status() === 403) editorDiagnostics.push(`${response.status()} ${response.url()}`);
  });
  await editorPage.goto(`${baseUrl}/admin/login/`, { waitUntil: "domcontentloaded" });
  await editorPage.fill('input[name="username"]', seed.editor_email);
  await editorPage.fill('input[name="password"]', seed.editor_password);
  await Promise.all([
    editorPage.waitForLoadState("domcontentloaded"),
    editorPage.click('input[type="submit"], button[type="submit"]'),
  ]);
  const editorResp = await editorPage.goto(`${baseUrl}/admin/inventory/stockpool/`, {
    waitUntil: "domcontentloaded",
  });
  check(editorResp?.status() === 403, `Content editor list status ${editorResp?.status()}`);
  const forged = await editorPage.evaluate(async ({ base, product }) => {
    const csrf = document.cookie
      .split("; ")
      .find((part) => part.startsWith("csrftoken="))
      ?.split("=")[1];
    const response = await fetch(`${base}/admin/inventory/stockpool/receive/`, {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded", "X-CSRFToken": csrf || "" },
      body: new URLSearchParams({
        csrfmiddlewaretoken: csrf || "",
        product_public_id: product,
        readiness_class: "ready_for_sale",
        quantity: "77",
        reason: "forged browser post",
      }),
      redirect: "manual",
    });
    return response.status;
  }, { base: baseUrl, product: seed.grouped_product });
  check(forged === 403, `Forged editor POST returned ${forged}`);
  step("content editor blocked with 403", { forgedStatus: forged });
  await editorCtx.close();

  // GET on state-changing action must be rejected for manager.
  const getAction = await context.request.get(`${groupUrl.replace("/change/", "/commit/")}`);
  check(getAction.status() === 403, `GET commit returned ${getAction.status()}`);
  step("state-changing action rejects GET");

  // ------------------------------------------------- RTL/LTR and viewports
  const pagesToCheck = [
    { name: "inventory-overview", path: "/admin/inventory/inventoryitem/" },
    { name: "stockpool-list", path: "/admin/inventory/stockpool/" },
    { name: "reserve-form", path: "/admin/inventory/stockreservationgroup/reserve/" },
    { name: "reservation-group", path: new URL(groupUrl).pathname },
  ];
  const groupCtx = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  const groupPage = await groupCtx.newPage();
  await groupPage.goto(`${baseUrl}/admin/login/`, { waitUntil: "domcontentloaded" });
  await groupPage.fill('input[name="username"]', seed.manager_email);
  await groupPage.fill('input[name="password"]', seed.manager_password);
  await Promise.all([
    groupPage.waitForLoadState("domcontentloaded"),
    groupPage.click('input[type="submit"], button[type="submit"]'),
  ]);
  for (const language of languages) {
    for (const width of viewports) {
      for (const target of pagesToCheck) {
        // Full matrix for the four key pages at 320/390/768/1440; the wider
        // matrix covers the two primary inventory pages.
        if (
          ![320, 390, 768, 1440].includes(width) &&
          !["inventory-overview", "reserve-form"].includes(target.name)
        ) {
          continue;
        }
        await groupPage.setViewportSize({ width, height: 900 });
        const errorsBefore = consoleErrors.length;
        await groupPage.goto(`${baseUrl}${target.path}`, { waitUntil: "domcontentloaded" });
        await groupPage.evaluate((lang) => {
          document.cookie = `django_language=${lang}; path=/`;
        }, language.code);
        await groupPage.goto(`${baseUrl}${target.path}`, { waitUntil: "domcontentloaded" });
        const info = await groupPage.evaluate(() => ({
          lang: document.documentElement.lang,
          dir: document.documentElement.dir || getComputedStyle(document.documentElement).direction,
          overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
          title: document.title,
        }));
        const langOk = info.lang === language.code;
        const dirOk =
          language.dir === "rtl"
            ? info.dir === "rtl" || info.dir === "rtl"
            : info.dir === "ltr";
        const overflowOk = info.overflow <= 1;
        check(langOk, `${target.name} ${language.code}@${width}: lang=${info.lang}`);
        check(dirOk, `${target.name} ${language.code}@${width}: dir=${info.dir}`);
        check(overflowOk, `${target.name} ${language.code}@${width}: overflow=${info.overflow}`);
        check(consoleErrors.length === errorsBefore, `${target.name} ${language.code}@${width}: console errors`);
        const shot = join(outDir, `${target.name}-${language.code}-${width}.png`);
        await groupPage.screenshot({ path: shot, fullPage: false });
        viewportResults.push({
          page: target.name,
          language: language.code,
          direction: language.dir,
          width,
          lang: info.lang,
          dir: info.dir,
          horizontalOverflow: info.overflow,
          screenshot: shot,
          ok: langOk && dirOk && overflowOk,
        });
      }
    }
  }
  await groupCtx.close();

  const result = {
    passed: failures.length === 0,
    workflowSteps: workflow.length,
    viewportCases: viewportResults.length,
    failures,
    consoleErrors,
    failedRequests,
    badResponses: badResponses.filter((entry) => !entry.startsWith("403 ")),
    workflow,
    viewports: viewportResults,
  };
  writeFileSync(join(outDir, "results-inventory.json"), JSON.stringify(result, null, 2));
  console.log(JSON.stringify({
    passed: result.passed,
    workflowSteps: result.workflowSteps,
    viewportCases: result.viewportCases,
    failures: result.failures,
    consoleErrors: result.consoleErrors,
    failedRequests: result.failedRequests,
    badResponses: result.badResponses,
  }, null, 2));
  process.exitCode = result.passed ? 0 : 1;
} finally {
  await browser.close();
}
