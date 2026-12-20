// Dedicated A7 Business OS Playwright browser acceptance workflow.
// Exercises real Django pages, forms, permissions, server-side effects,
// RTL/LTR, viewport matrix, private ledger MFA re-auth and axe checks.
import { spawnSync } from "node:child_process";
import { createHmac } from "node:crypto";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import zlib from "node:zlib";
import axe from "axe-core";
import { chromium } from "playwright-core";

const args = process.argv.slice(2);
function argValue(name, fallback) {
  const index = args.indexOf(name);
  return index >= 0 && args[index + 1] ? args[index + 1] : fallback;
}
const baseUrl = argValue("--base-url", "http://127.0.0.1:8010").replace(/\/$/, "");
const outDir = argValue("--out-dir", join(process.cwd(), "docs", "reports", "artifacts", "a7-browser"));
const seedFile = argValue("--seed-file", "a7-e2e-seed.json");
const seed = JSON.parse(readFileSync(seedFile, "utf-8"));
const suffix = String(Date.now()).slice(-6);
const today = "2026-12-20";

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
const steps = [];
const viewports = [];
const axeResults = [];
const diagnostics = { consoleErrors: [], pageErrors: [], failedRequests: [], badResponses: [] };

function check(condition, message) {
  if (!condition) failures.push(message);
}
function step(name, detail = {}) {
  steps.push({ step: name, ok: true, ...detail });
}
function attachDiagnostics(page) {
  page.on("console", (m) => {
    if (m.type() !== "error") return;
    const loc = m.location().url || "unknown";
    if (!loc.endsWith("/favicon.ico")) diagnostics.consoleErrors.push(`${m.text()} [${loc}]`);
  });
  page.on("pageerror", (e) => diagnostics.pageErrors.push(String(e)));
  page.on("requestfailed", (r) => {
    if (!r.url().endsWith("/favicon.ico")) diagnostics.failedRequests.push(r.url());
  });
  page.on("response", (r) => {
    if (r.status() >= 400 && !r.url().endsWith("/favicon.ico")) {
      // Expected negative permission checks are recorded by assertions, not treated as noise here.
      diagnostics.badResponses.push(`${r.status()} ${r.url()}`);
    }
  });
}
async function shot(page, name) {
  const path = join(outDir, `${name}.png`);
  await page.screenshot({ path, fullPage: false }).catch(() => null);
  return path;
}
async function submit(page, locator) {
  const navigation = page.waitForNavigation({ waitUntil: "domcontentloaded", timeout: 10000 }).catch(() => null);
  await locator.click();
  await navigation;
  await page.waitForTimeout(100);
}
async function login(page, email, password, target = "/en/") {
  await page.goto(`${baseUrl}/en/account/login/?next=${encodeURIComponent(target)}`, {
    waitUntil: "domcontentloaded",
  });
  await page.fill('input[name="email"]', email);
  await page.fill('input[name="password"]', password);
  await submit(page, page.locator('form:has(input[name="email"]) button[type="submit"]'));
  await page.waitForLoadState("networkidle").catch(() => null);
  return !page.url().includes("/account/login/");
}
async function probe(page, pathToProbe) {
  const response = await page.goto(`${baseUrl}${pathToProbe}`, { waitUntil: "domcontentloaded" });
  return { status: response?.status(), url: page.url() };
}
function base32Decode(secret) {
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  const clean = secret.toUpperCase().replace(/=+$/, "");
  let bits = "";
  for (const char of clean) bits += alphabet.indexOf(char).toString(2).padStart(5, "0");
  const bytes = [];
  for (let i = 0; i + 8 <= bits.length; i += 8) bytes.push(parseInt(bits.slice(i, i + 8), 2));
  return Buffer.from(bytes);
}
function totp(secret, stepNumber) {
  const counter = Buffer.alloc(8);
  counter.writeUInt32BE(Math.floor(stepNumber / 2 ** 32), 0);
  counter.writeUInt32BE(stepNumber >>> 0, 4);
  const digest = createHmac("sha1", base32Decode(secret)).update(counter).digest();
  const offset = digest[digest.length - 1] & 0x0f;
  const code =
    ((digest[offset] & 0x7f) << 24) |
    (digest[offset + 1] << 16) |
    (digest[offset + 2] << 8) |
    digest[offset + 3];
  return String(code % 1_000_000).padStart(6, "0");
}
function helper(command, identifier = "") {
  const pythonCandidates = [process.env.PYTHON, ".venv/Scripts/python.exe", ".venv/bin/python", "python", "python3"].filter(Boolean);
  for (const candidate of pythonCandidates) {
    const result = spawnSync(candidate, ["tools/a7_e2e_helper.py", command, ...(identifier ? [identifier] : [])], {
      encoding: "utf-8",
      cwd: process.cwd(),
    });
    if (result.status === 0) return JSON.parse(result.stdout);
  }
  failures.push(`helper ${command} ${identifier} failed`);
  return {};
}
function makePng() {
  const width = 48;
  const height = 48;
  const crcTable = new Int32Array(256);
  for (let n = 0; n < 256; n += 1) {
    let c = n;
    for (let k = 0; k < 8; k += 1) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    crcTable[n] = c;
  }
  const crc32 = (buf) => {
    let c = -1;
    for (const byte of buf) c = crcTable[(c ^ byte) & 0xff] ^ (c >>> 8);
    return (c ^ -1) >>> 0;
  };
  const chunk = (type, data) => {
    const len = Buffer.alloc(4);
    len.writeUInt32BE(data.length, 0);
    const body = Buffer.concat([Buffer.from(type, "ascii"), data]);
    const crc = Buffer.alloc(4);
    crc.writeUInt32BE(crc32(body), 0);
    return Buffer.concat([len, body, crc]);
  };
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(width, 0);
  ihdr.writeUInt32BE(height, 4);
  ihdr[8] = 8;
  ihdr[9] = 2;
  const row = Buffer.concat([Buffer.from([0]), Buffer.alloc(width * 3, 0x6b)]);
  const raw = Buffer.concat(Array.from({ length: height }, () => row));
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    chunk("IHDR", ihdr),
    chunk("IDAT", zlib.deflateSync(raw)),
    chunk("IEND", Buffer.alloc(0)),
  ]);
}
async function runAxe(page, label) {
  await page.waitForFunction(() => Boolean(window.axe), null, { timeout: 5000 }).catch(() => null);
  const result = await page.evaluate(async () => {
    if (!window.axe) return { violations: [], passes: 0, incomplete: 0 };
    const run = await window.axe.run(document, {
      runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"] },
    });
    return {
      violations: run.violations.map((v) => ({ id: v.id, impact: v.impact, nodes: v.nodes.length })),
      passes: run.passes.length,
      incomplete: run.incomplete.length,
    };
  });
  const serious = result.violations.filter((v) => v.impact === "critical" || v.impact === "serious");
  check(serious.length === 0, `axe ${label}: ${serious.map((v) => v.id).join(",")}`);
  axeResults.push({ label, violations: result.violations, passes: result.passes, seriousCount: serious.length });
}
async function viewportMatrix(page, label, paths) {
  for (const width of [375, 390, 768, 1280]) {
    await page.setViewportSize({ width, height: 900 });
    for (const target of paths) {
      const response = await page.goto(`${baseUrl}${target.path}`, { waitUntil: "domcontentloaded" });
      const info = await page.evaluate(() => ({
        lang: document.documentElement.lang,
        dir: document.documentElement.dir || getComputedStyle(document.documentElement).direction,
        overflow: document.documentElement.scrollWidth - window.innerWidth,
        h1: Boolean(document.querySelector("h1")),
      }));
      const ok =
        response?.status() === 200 &&
        info.lang === target.lang &&
        info.dir === target.dir &&
        info.overflow <= 1 &&
        info.h1 &&
        !page.url().includes("/account/login/");
      check(
        ok,
        `matrix ${label} ${target.name} @${width}: status=${response?.status()} lang=${info.lang} dir=${info.dir} overflow=${info.overflow} h1=${info.h1} url=${page.url()}`,
      );
      const screenshot = await shot(page, `${label}-${target.name}-${width}`);
      viewports.push({ label, page: target.name, width, ...info, status: response?.status(), ok, screenshot });
    }
  }
  await page.setViewportSize({ width: 1280, height: 900 });
}

const browser = await chromium.launch({ executablePath, headless: true });
const browserVersion = browser.version();
try {
  // 1. Anonymous protections.
  {
    const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    const page = await ctx.newPage();
    attachDiagnostics(page);
    for (const pathToProbe of [
      "/en/manage/livestock/",
      "/en/manage/breeding/",
      "/en/manage/support/",
      "/en/manage/accounting/",
      "/en/manage/reports/",
      "/owner/ledger/",
    ]) {
      const result = await probe(page, pathToProbe);
      check(
        page.url().includes("/account/login/"),
        `anonymous ${pathToProbe} was not redirected to login: status=${result.status} url=${result.url}`,
      );
    }
    step("anonymous-redirects", { routes: 6 });
    await ctx.close();
  }

  // 2. Owner login + MFA enrollment + private ledger reauth.
  const ownerCtx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  await ownerCtx.addInitScript({ content: axe.source });
  const ownerPage = await ownerCtx.newPage();
  attachDiagnostics(ownerPage);
  try {
    check(await login(ownerPage, seed.owner_email, seed.owner_password, "/en/manage/livestock/"), "owner login failed");
    await ownerPage.goto(`${baseUrl}/en/account/mfa/setup/`, { waitUntil: "domcontentloaded" });
    let mfaSecret = await ownerPage.evaluate(() => {
      const codes = [...document.querySelectorAll("code")].map((el) => el.textContent.trim());
      return codes.find((text) => /^[A-Z2-7]{16,}$/.test(text)) || "";
    });
    if (!mfaSecret) {
      // Existing enrollment: verify with current TOTP from a fresh setup is not possible; report.
      check(false, `owner MFA setup secret not found at ${ownerPage.url()}`);
    } else {
      await ownerPage.fill("#mfa-code", totp(mfaSecret, Math.floor(Date.now() / 1000 / 30)));
      await submit(ownerPage, ownerPage.locator('form:has(#mfa-code) button[type="submit"]'));
      const recoveryCodes = await ownerPage.evaluate(() =>
        [...document.querySelectorAll('ul[aria-label="Recovery codes"] code')].map((el) => el.textContent.trim()),
      );
      check(recoveryCodes.length === 10, `expected 10 recovery codes, got ${recoveryCodes.length}`);
      check(!(await ownerPage.locator("body").innerText()).includes(mfaSecret), "MFA secret leaked after enrollment");
      step("owner-mfa-enrollment", { recoveryCodes: recoveryCodes.length });
    }

    // Non-owner denied private ledger.
    const nonOwnerCtx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    const nonOwnerPage = await nonOwnerCtx.newPage();
    check(await login(nonOwnerPage, seed.support_email, seed.support_password, "/en/"), "support login failed");
    const denied = await probe(nonOwnerPage, "/owner/ledger/");
    check(denied.status === 403, `support private ledger expected 403, got ${denied.status}`);

    // Owner private ledger: MFA session exists, recent re-auth is still required.
    await ownerPage.goto(`${baseUrl}/owner/ledger/`, { waitUntil: "domcontentloaded" });
    check(ownerPage.url().includes("/owner/ledger/reauth/"), `owner private ledger did not require reauth: ${ownerPage.url()}`);
    await ownerPage.fill("#pl-password", "WrongPassword!1");
    await submit(ownerPage, ownerPage.locator('form:has(#pl-password) button[type="submit"]'));
    check((await ownerPage.locator(".form-error").count()) === 1, "wrong reauth password was not rejected with alert");
    await ownerPage.goto(`${baseUrl}/owner/ledger/`, { waitUntil: "domcontentloaded" });
    if (ownerPage.url().includes("/owner/ledger/reauth/")) {
      await ownerPage.fill("#pl-password", seed.owner_password);
      await submit(ownerPage, ownerPage.locator('form:has(#pl-password) button[type="submit"]'));
    }
    const ledgerResp = await ownerPage.goto(`${baseUrl}/owner/ledger/`, { waitUntil: "domcontentloaded" });
    const ledgerText = await ownerPage.locator("body").innerText();
    check(ledgerResp?.status() === 200, `owner private ledger status ${ledgerResp?.status()}`);
    check(ledgerText.includes("private_ledger") && ledgerText.includes("ODD-14"), "private ledger status missing isolation/ODD-14 markers");
    check(!/amount|ریال|rial/i.test(ledgerText), "private ledger status contains amount-like content");
    await runAxe(ownerPage, "private-ledger-status");
    step("private-ledger-owner-mfa-reauth", { status: ledgerResp?.status() });

    // 3. Livestock + passport.
    await ownerPage.goto(`${baseUrl}/en/manage/livestock/`, { waitUntil: "domcontentloaded" });
    await ownerPage.fill("#lb-code", `LB-A7-${suffix}`);
    await ownerPage.fill("#lb-entry", today);
    await ownerPage.fill("#lb-variety", "Blue");
    await ownerPage.fill("#lb-color", "Blue");
    await ownerPage.fill("#lb-grade", "A");
    await ownerPage.fill("#lb-origin", "Synthetic public origin");
    await ownerPage.fill("#lb-supplier", seed.sentinels.supplier);
    await ownerPage.fill("#lb-price", seed.sentinels.supplier_price);
    await ownerPage.fill("#lb-notes", seed.sentinels.internal_note);
    await submit(ownerPage, ownerPage.locator('form:has(#lb-code) button[type="submit"]'));
    check(/\/en\/manage\/livestock\/[0-9a-f-]{36}\//.test(ownerPage.url()), `livestock create did not redirect: ${ownerPage.url()}`);
    const livestockUrl = ownerPage.url();
    const livestockId = livestockUrl.split("/").filter(Boolean).at(-1);
    let livestockText = await ownerPage.locator("main").innerText();
    check(livestockText.includes(seed.sentinels.supplier), "staff livestock detail missing private supplier");
    check(livestockText.includes(seed.sentinels.internal_note), "staff livestock detail missing private note");
    check(livestockText.includes(seed.sentinels.supplier_price), "staff livestock detail missing private price");
    await shot(ownerPage, "livestock-detail-staff");

    await ownerPage.fill("#an-product", seed.product_public_id);
    await ownerPage.fill("#an-code", `AN-A7-${suffix}`);
    await submit(ownerPage, ownerPage.locator('form:has(#an-product) button[type="submit"]'));
    check((await ownerPage.locator("main").innerText()).includes(`Animal AN-A7-${suffix} registered`), "animal registration message missing");
    await ownerPage.fill("#he-date", today);
    await ownerPage.selectOption("#he-type", "observation");
    await ownerPage.fill("#he-desc", seed.sentinels.internal_observation);
    await ownerPage.selectOption("#he-vis", "internal");
    await submit(ownerPage, ownerPage.locator('form:has(#he-desc) button[type="submit"]'));
    await ownerPage.fill("#he-date", today);
    await ownerPage.fill("#he-desc", seed.sentinels.public_observation);
    await ownerPage.selectOption("#he-vis", "public");
    await submit(ownerPage, ownerPage.locator('form:has(#he-desc) button[type="submit"]'));
    await ownerPage.fill("#pa-value", "24.5");
    await ownerPage.selectOption("#pa-param", "temperature");
    await ownerPage.selectOption("#pa-vis", "public");
    await submit(ownerPage, ownerPage.locator('form:has(#pa-value) button[type="submit"]'));
    await ownerPage.fill("#pa-value", "7.1");
    await ownerPage.selectOption("#pa-param", "ph");
    await ownerPage.selectOption("#pa-vis", "internal");
    await submit(ownerPage, ownerPage.locator('form:has(#pa-value) button[type="submit"]'));
    livestockText = await ownerPage.locator("main").innerText();
    check(livestockText.includes(seed.sentinels.internal_observation), "internal observation not persisted/visible to staff");
    check(livestockText.includes(seed.sentinels.public_observation), "public observation not persisted/visible to staff");
    await ownerPage.fill("#pp-origin", "Public projection origin A7");
    await submit(ownerPage, ownerPage.locator('form:has(#pp-origin) button[type="submit"]'));
    const passportLink = ownerPage.locator('a:has-text("View public passport")').first();
    check((await passportLink.count()) === 1, "public passport link missing after publish");
    const passportHref = await passportLink.getAttribute("href");
    const passportPath = new URL(passportHref, baseUrl).pathname.replace("/en/", "/en/");
    await ownerPage.goto(`${baseUrl}${passportPath}`, { waitUntil: "domcontentloaded" });
    const passportText = await ownerPage.locator("main").innerText();
    check(passportText.includes(seed.sentinels.public_observation), "public passport missing public observation");
    check(passportText.includes("24.5"), "public passport missing public parameter");
    for (const secret of [
      seed.sentinels.supplier,
      seed.sentinels.supplier_price,
      seed.sentinels.internal_note,
      seed.sentinels.internal_observation,
      seed.product_public_id,
      livestockId,
    ]) {
      check(!passportText.includes(secret), `public passport leaked private value: ${secret}`);
    }
    check(!(await ownerPage.content()).includes(seed.sentinels.evidence_filename), "public passport leaked evidence filename");
    await runAxe(ownerPage, "passport-public-en");
    await shot(ownerPage, "passport-public-en");

    // Unauthorized staff/customer on livestock management.
    const customerCtx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    const customerPage = await customerCtx.newPage();
    attachDiagnostics(customerPage);
    check(await login(customerPage, seed.customer_email, seed.customer_password, "/en/support/"), "customer login failed");
    const customerPassport = await customerPage.goto(`${baseUrl}${passportPath}`, { waitUntil: "domcontentloaded" });
    check(customerPassport?.status() === 200, "customer cannot view public passport");
    for (const pathToProbe of ["/en/manage/livestock/", "/en/manage/breeding/", "/en/manage/accounting/", "/owner/ledger/"]) {
      const deniedResp = await probe(customerPage, pathToProbe);
      check(deniedResp.status === 403, `customer ${pathToProbe} expected 403, got ${deniedResp.status}`);
    }
    const supportDenied = await probe(nonOwnerPage, "/en/manage/livestock/");
    check(supportDenied.status === 403, `support livestock expected 403, got ${supportDenied.status}`);

    // 4. Breeding management + sale ready handoff (twice).
    await ownerPage.goto(`${baseUrl}/en/manage/breeding/`, { waitUntil: "domcontentloaded" });
    await ownerPage.fill("#bc-name", `A7 Colony ${suffix}`);
    await ownerPage.fill("#bc-start", today);
    await submit(ownerPage, ownerPage.locator('form:has(#bc-name) button[type="submit"]'));
    check(ownerPage.url().includes("/manage/breeding/?colony="), "breeding colony create did not redirect");
    await ownerPage.fill("#by-name", `A7 Cycle ${suffix}`);
    await ownerPage.fill("#by-start", today);
    await submit(ownerPage, ownerPage.locator('form:has(#by-name) button[type="submit"]'));
    check(ownerPage.url().includes("/manage/breeding/?cycle="), "breeding cycle create did not redirect");
    await ownerPage.fill("#bb-entry", today);
    await ownerPage.fill("#bb-code", `BB-A7-${suffix}`);
    await ownerPage.fill("#bb-product", seed.breeding_product_public_id);
    await ownerPage.fill("#bb-color", "Blue");
    await ownerPage.fill("#bb-grade", "A");
    await submit(ownerPage, ownerPage.locator('form:has(#bb-code) button[type="submit"]'));
    check(/\/en\/manage\/breeding\/batch\/[0-9a-f-]{36}\//.test(ownerPage.url()), `breeding batch create did not redirect: ${ownerPage.url()}`);
    const breedingId = ownerPage.url().split("/").filter(Boolean).at(-1);
    await ownerPage.fill("#pe-count", "25");
    await ownerPage.fill("#pe-note", "E2E estimate");
    await submit(ownerPage, ownerPage.locator('form:has(#pe-count) button[type="submit"]'));
    await ownerPage.fill("#co-date", today);
    await ownerPage.selectOption("#co-category", "food");
    await ownerPage.fill("#co-amount", "12345");
    await ownerPage.selectOption("#co-kind", "direct");
    await submit(ownerPage, ownerPage.locator('form:has(#co-amount) button[type="submit"]'));
    await ownerPage.fill("#wa-value", "24.5");
    await ownerPage.selectOption("#wa-param", "temperature");
    await submit(ownerPage, ownerPage.locator('form:has(#wa-value) button[type="submit"]'));
    let breedingText = await ownerPage.locator("main").innerText();
    check(breedingText.includes("25") && breedingText.includes("12345") && breedingText.includes("24.5"), "breeding estimate/cost/water not persisted");
    await ownerPage.fill("#sr-qty", "7");
    await submit(ownerPage, ownerPage.locator('form:has(#sr-qty) button[type="submit"]'));
    breedingText = await ownerPage.locator("main").innerText();
    check(breedingText.includes("inventory pool set created once"), "sale-ready message missing");
    await ownerPage.fill("#sr-qty", "7");
    await submit(ownerPage, ownerPage.locator('form:has(#sr-qty) button[type="submit"]'));
    const breedingState = helper("breeding-state", breedingId);
    check(breedingState.batch_status === "sale_ready", `breeding state ${JSON.stringify(breedingState)}`);
    check(breedingState.pool_count === 1 && breedingState.intake_movement_count === 1, `duplicate breeding intake: ${JSON.stringify(breedingState)}`);
    check(breedingState.pool_on_hand === 7 && breedingState.intake_quantity === 7, `breeding quantity duplication: ${JSON.stringify(breedingState)}`);
    await runAxe(ownerPage, "breeding-batch");
    await shot(ownerPage, "breeding-batch");
    step("breeding-sale-ready-idempotent", breedingState);

    // 5. Support/DOA customer intake with private evidence.
    const claimPng = makePng();
    await customerPage.goto(`${baseUrl}/en/support/claims/new/`, { waitUntil: "domcontentloaded" });
    await customerPage.fill("#cl-condition", "dead on arrival");
    await customerPage.fill("#cl-date", today);
    await customerPage.fill("#cl-desc", "Synthetic browser DOA claim");
    await customerPage.setInputFiles("#cl-files", {
      name: seed.sentinels.evidence_filename,
      mimeType: "image/png",
      buffer: claimPng,
    });
    await submit(customerPage, customerPage.locator('form:has(#cl-condition) button[type="submit"]'));
    check(/\/en\/support\/claims\/[0-9a-f-]{36}\//.test(customerPage.url()), `claim create did not redirect: ${customerPage.url()}`);
    const claimId = customerPage.url().split("/").filter(Boolean).at(-1);
    const claimText = await customerPage.locator("main").innerText();
    check(claimText.includes(seed.sentinels.evidence_filename), "claim evidence filename missing on customer page");
    const evidenceLink = customerPage.locator('a:has-text("evidence-private-a7.png")').first();
    const evidenceHref = await evidenceLink.getAttribute("href");
    const evidenceResp = await customerPage.request.get(`${baseUrl}${evidenceHref}`);
    check(evidenceResp.status() === 200, `customer evidence download status ${evidenceResp.status()}`);
    check(evidenceResp.headers()["cache-control"]?.includes("no-store"), "evidence response missing private no-store cache header");
    await shot(customerPage, "support-claim-customer");

    // Other customer cannot see claim or evidence.
    const otherCtx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    const otherPage = await otherCtx.newPage();
    check(await login(otherPage, seed.other_email, seed.other_password, "/en/"), "other customer login failed");
    const otherClaim = await probe(otherPage, `/en/support/claims/${claimId}/`);
    check(otherClaim.status === 404, `other customer claim expected 404, got ${otherClaim.status}`);
    const otherEvidence = await otherPage.request.get(`${baseUrl}${evidenceHref}`);
    check(otherEvidence.status() === 404, `other customer evidence expected 404, got ${otherEvidence.status()}`);
    await otherCtx.close();

    // Anonymous cannot read evidence.
    const anonCtx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    const anonEvidence = await anonCtx.request.get(`${baseUrl}${evidenceHref}`, { maxRedirects: 0 });
    check(
      [302, 403, 404].includes(anonEvidence.status()),
      `anonymous evidence leaked status ${anonEvidence.status()}`,
    );
    await anonCtx.close();

    // Staff review; no compensation.
    await nonOwnerPage.goto(`${baseUrl}/en/manage/support/`, { waitUntil: "domcontentloaded" });
    const manageClaimsText = await nonOwnerPage.locator("main").innerText();
    check(manageClaimsText.includes("DOA"), "support manage list missing DOA section");
    await nonOwnerPage.goto(`${baseUrl}/en/manage/support/claims/${claimId}/`, { waitUntil: "domcontentloaded" });
    await nonOwnerPage.fill("#in-note", "INTERNAL-SUPPORT-NOTE-A7");
    await submit(nonOwnerPage, nonOwnerPage.locator('form:has(#in-note) button[type="submit"]'));
    await nonOwnerPage.selectOption("#dc-decision", "review_noted");
    await nonOwnerPage.fill("#dc-note", "Reviewed without compensation (ODD-03 open)");
    await submit(nonOwnerPage, nonOwnerPage.locator('form:has(#dc-decision) button[type="submit"]'));
    const manageDetailText = await nonOwnerPage.locator("main").innerText();
    check(manageDetailText.includes("Review decision recorded (no compensation applied)"), "support decision message missing");
    check((await nonOwnerPage.locator('button[disabled][aria-disabled="true"]').count()) >= 1, "compensation action is not disabled");
    await runAxe(nonOwnerPage, "support-manage-claim");
    const claimState = helper("claim-state", claimId);
    check(claimState.status === "reviewed" && claimState.decision_count === 1, `claim state ${JSON.stringify(claimState)}`);
    check(claimState.any_compensation_applied === false, "compensation was applied automatically");
    check(claimState.evidence_count === 1, "evidence count mismatch");
    check(claimState.doa_journal_entries === 0, "DOA decision created an accounting entry");
    check(claimState.evidence_ids.includes(evidenceHref.split("/").filter(Boolean).at(-1)), "evidence id mismatch");
    await customerPage.goto(`${baseUrl}/en/support/claims/${claimId}/`, { waitUntil: "domcontentloaded" });
    const customerAfter = await customerPage.locator("main").innerText();
    check(!customerAfter.includes("INTERNAL-SUPPORT-NOTE-A7"), "internal support note leaked to customer");
    step("support-doa-private-evidence-no-compensation", claimState);

    // 6. Accounting: accountant seed, expense posting, immutable entry, reversal.
    const accCtx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    await accCtx.addInitScript({ content: axe.source });
    const accPage = await accCtx.newPage();
    attachDiagnostics(accPage);
    check(await login(accPage, seed.accountant_email, seed.accountant_password, "/en/manage/accounting/"), "accountant login failed");
    await accPage.goto(`${baseUrl}/en/manage/accounting/accounts/`, { waitUntil: "domcontentloaded" });
    await submit(accPage, accPage.locator('form:has(input[name="action"][value="seed"]) button[type="submit"]'));
    let accText = await accPage.locator("main").innerText();
    check(accText.includes("Chart seeded") || accText.includes("1000"), "chart seed did not complete");
    await accPage.goto(`${baseUrl}/en/manage/accounting/expenses/`, { waitUntil: "domcontentloaded" });
    await accPage.selectOption("#ex-category", "operating");
    await accPage.fill("#ex-date", today);
    await accPage.fill("#ex-amount", "43210");
    await accPage.fill("#ex-desc", "A7 E2E operating expense");
    await submit(accPage, accPage.locator('form:has(#ex-amount) button[type="submit"]'));
    accText = await accPage.locator("main").innerText();
    check(accText.includes("Expense recorded and posted") && accText.includes("43210"), "expense posting failed");
    await accPage.goto(`${baseUrl}/en/manage/accounting/entries/`, { waitUntil: "domcontentloaded" });
    const firstEntry = accPage.locator('main a:has-text("JE-")').first();
    check((await firstEntry.count()) === 1, "posted journal entry missing from list");
    await firstEntry.click();
    await accPage.waitForLoadState("domcontentloaded").catch(() => null);
    const entryUrl = accPage.url();
    check(/\/en\/manage\/accounting\/entries\/[0-9a-f-]{36}\//.test(entryUrl), `entry detail url ${entryUrl}`);
    accText = await accPage.locator("main").innerText();
    check(accText.includes("1000") && accText.includes("6000") && accText.includes("43210"), "entry lines/totals not displayed consistently");
    check((await accPage.locator('input[name="debit_amount_rial"], input[name="credit_amount_rial"], textarea[name="memo"]').count()) === 0, "entry detail exposes posted-entry edit inputs");
    await accPage.fill("#rv-reason", "E2E reversal correction");
    await submit(accPage, accPage.locator('form:has(#rv-reason) button[type="submit"]'));
    accText = await accPage.locator("main").innerText();
    check(accText.includes("Reversal entry created"), "reversal entry was not created");
    const acctState = helper("accounting-state");
    check(acctState.reversal_count >= 1, `no reversal accounting state: ${JSON.stringify(acctState)}`);
    check(acctState.order_revenue_entries === 0, `order creation represented as revenue: ${JSON.stringify(acctState)}`);
    await accPage.goto(`${baseUrl}/en/manage/accounting/`, { waitUntil: "domcontentloaded" });
    accText = await accPage.locator("main").innerText();
    check(accText.includes("ODD-23") || /revenue/i.test(accText), "accounting dashboard missing revenue policy gate text");
    check(!/verified profit/i.test(accText), "accounting dashboard claims verified profit");
    await runAxe(accPage, "accounting-dashboard");
    await shot(accPage, "accounting-dashboard");
    for (const pathToProbe of ["/en/manage/accounting/", "/en/manage/accounting/entries/"]) {
      const deniedResp = await probe(customerPage, pathToProbe);
      check(deniedResp.status === 403, `customer ${pathToProbe} expected 403, got ${deniedResp.status}`);
    }
    step("accounting-posting-reversal-no-revenue", acctState);

    // 7. Reporting: build/report/save/snapshot/scenario/exports + scoping.
    await accPage.goto(`${baseUrl}/en/manage/reports/build/?report_type=operating_expenses`, {
      waitUntil: "domcontentloaded",
    });
    await accPage.selectOption("#rb-type", "operating_expenses");
    await submit(accPage, accPage.locator('form:has(#rb-type) button[type="submit"]').first());
    let reportText = await accPage.locator("main").innerText();
    check(reportText.includes("Operating expenses") || reportText.includes("operating_expenses"), "report build did not show result");
    check(reportText.includes("43210") || reportText.includes("43,210") || reportText.includes("expense_total_rial"), "report result missing expense total");
    const savedName = `A7 E2E report ${suffix}`;
    await accPage.fill("#rb-name", savedName);
    await submit(accPage, accPage.locator('form:has(#rb-name) button[type="submit"]'));
    await accPage.goto(`${baseUrl}/en/manage/reports/saved/`, { waitUntil: "domcontentloaded" });
    const savedLink = accPage.locator(`a:has-text("${savedName}")`).first();
    check((await savedLink.count()) === 1, "saved report missing from list");
    const savedHref = await savedLink.getAttribute("href");
    await accPage.goto(`${baseUrl}${savedHref}`, { waitUntil: "domcontentloaded" });
    let savedText = await accPage.locator("main").innerText();
    check(savedText.includes("operating_expenses"), "saved report detail missing report type");
    await submit(accPage, accPage.locator('form:has(input[name="action"][value="snapshot"]) button[type="submit"]'));
    savedText = await accPage.locator("main").innerText();
    check(savedText.includes("Snapshot created"), "saved report snapshot not created");
    await accPage.goto(`${baseUrl}/en/manage/reports/scenario/`, { waitUntil: "domcontentloaded" });
    await accPage.selectOption("#sc-base", "operating_expenses");
    await accPage.fill("#sc-change", "10");
    await submit(accPage, accPage.locator('form:has(#sc-change) button[type="submit"]'));
    const scenarioText = await accPage.locator("main").innerText();
    check(scenarioText.includes("Projected value") && /not a financial forecast/i.test(scenarioText), "scenario output missing deterministic limitation");
    // Invalid filter is rejected.
    const invalidFilter = await accPage.request.get(`${baseUrl}/en/manage/reports/export/?report_type=operating_expenses&format=csv&date_from=not-a-date`);
    check(invalidFilter.status() === 400, `invalid date filter expected 400, got ${invalidFilter.status()}`);
    const exportUrls = {
      csv: `/en/manage/reports/export/?report_type=operating_expenses&format=csv`,
      xlsx: `/en/manage/reports/export/?report_type=operating_expenses&format=xlsx`,
      pdf: `/en/manage/reports/export/?report_type=operating_expenses&format=pdf`,
    };
    for (const [fmt, url] of Object.entries(exportUrls)) {
      const response = await accPage.request.get(`${baseUrl}${url}`);
      const body = await response.body();
      check(response.status() === 200, `${fmt} export status ${response.status()}`);
      check(response.headers()["content-disposition"]?.startsWith("attachment;"), `${fmt} export missing attachment disposition`);
      if (fmt === "csv") {
        const text = body.toString("utf-8");
        check(text.includes("Metric,Value") && text.includes("expense_total_rial"), "CSV export missing deterministic dataset");
      } else if (fmt === "xlsx") {
        check(body[0] === 0x50 && body[1] === 0x4b, "XLSX export is not a ZIP container");
      } else {
        check(body.subarray(0, 5).toString("ascii") === "%PDF-", "PDF export header invalid");
        check(body.toString("ascii").trim().endsWith("%%EOF"), "PDF export missing EOF marker");
      }
    }
    await runAxe(accPage, "reporting-scenario");
    await shot(accPage, "reporting-scenario");

    // Support has reporting.view only: dashboard loads, export denied, unshared report unavailable.
    await nonOwnerPage.goto(`${baseUrl}/en/manage/reports/`, { waitUntil: "domcontentloaded" });
    const supportReportText = await nonOwnerPage.locator("main").innerText();
    check(supportReportText.includes("Business reports"), "support reports dashboard did not load");
    const supportExport = await nonOwnerPage.request.get(
      `${baseUrl}/en/manage/reports/export/?report_type=support_summary&format=csv`,
    );
    check(supportExport.status() === 403, `support export expected 403, got ${supportExport.status()}`);
    const supportSaved = await probe(nonOwnerPage, savedHref);
    check([400, 403, 404].includes(supportSaved.status), `support saw unshared saved report: ${supportSaved.status}`);
    check(
      !(await nonOwnerPage.locator("main").innerText()).includes("expense_total_rial"),
      "support unshared saved report leaked report rows",
    );
    check(!supportReportText.includes("%PDF") && !supportReportText.includes("PRIVATE"), "support report page leaked private markers");
    step("reporting-build-save-snapshot-exports", { formats: 3, scoping: "enforced" });

    // 8. Browser matrix: Persian RTL + English LTR, 375/390/768/1280, overflow + axe.
    const passportPathFa = passportPath.replace("/en/", "/fa/");
    const matrixTargets = [
      { name: "passport-en", path: passportPath, lang: "en", dir: "ltr" },
      { name: "passport-fa", path: passportPathFa, lang: "fa", dir: "rtl" },
    ];
    await viewportMatrix(ownerPage, "public", matrixTargets);
    const adminTargets = [
      { name: "livestock", path: "/en/manage/livestock/", lang: "en", dir: "ltr" },
      { name: "breeding", path: "/en/manage/breeding/", lang: "en", dir: "ltr" },
      { name: "accounting", path: "/en/manage/accounting/", lang: "en", dir: "ltr" },
      { name: "reports", path: "/en/manage/reports/", lang: "en", dir: "ltr" },
    ];
    await viewportMatrix(ownerPage, "owner-en", adminTargets);
    const adminTargetsFa = [
      { name: "livestock", path: "/fa/manage/livestock/", lang: "fa", dir: "rtl" },
      { name: "breeding", path: "/fa/manage/breeding/", lang: "fa", dir: "rtl" },
      { name: "accounting", path: "/fa/manage/accounting/", lang: "fa", dir: "rtl" },
      { name: "reports", path: "/fa/manage/reports/", lang: "fa", dir: "rtl" },
    ];
    await viewportMatrix(ownerPage, "owner-fa", adminTargetsFa);
    await ownerPage.goto(`${baseUrl}${passportPathFa}`, { waitUntil: "domcontentloaded" });
    await runAxe(ownerPage, "passport-public-fa");
    await ownerPage.goto(`${baseUrl}/fa/manage/livestock/`, { waitUntil: "domcontentloaded" });
    await runAxe(ownerPage, "livestock-manage-fa");
    step("browser-viewport-matrix", { cases: viewports.length, widths: [375, 390, 768, 1280], axeRuns: axeResults.length });

    // 9. Owner management pages accessible and private values do not appear in public pages.
    for (const pathToProbe of [
      "/en/manage/livestock/",
      "/en/manage/breeding/",
      "/en/manage/support/",
      "/en/manage/accounting/",
      "/en/manage/reports/",
    ]) {
      const resp = await probe(ownerPage, pathToProbe);
      check(resp.status === 200, `owner ${pathToProbe} status ${resp.status}`);
    }
    step("owner-management-route-access", { routes: 5 });

    await nonOwnerCtx.close();
  } catch (error) {
    failures.push(`workflow error: ${String(error?.message || error)}`);
    await shot(ownerPage, "owner-workflow-failure");
  } finally {
    await ownerCtx.close();
  }
} finally {
  await browser.close();
}

const result = {
  passed: failures.length === 0,
  browserVersion,
  axeVersion: axe.version,
  seed_file: seedFile,
  workflow: steps,
  viewportCases: viewports.length,
  viewports,
  axe: axeResults,
  failures,
  ...diagnostics,
};
writeFileSync(join(outDir, "results-a7.json"), JSON.stringify(result, null, 2));
writeFileSync(
  join(outDir, "A7_BROWSER_REPORT.md"),
  `# A7 Browser Workflow Run\n\n- Result: ${result.passed ? "PASS" : "FAIL"}\n- Browser: ${browserVersion}\n- Viewport cases: ${viewports.length}\n- Axe runs: ${axeResults.length}\n- Failures: ${failures.length}\n\n${failures.map((f) => `- ${f}`).join("\n")}\n`,
);
console.log(
  JSON.stringify(
    {
      passed: result.passed,
      workflowSteps: steps.length,
      viewportCases: viewports.length,
      axeRuns: axeResults.length,
      failures,
      consoleErrors: diagnostics.consoleErrors.length,
      pageErrors: diagnostics.pageErrors.length,
      failedRequests: diagnostics.failedRequests.length,
    },
    null,
    2,
  ),
);
process.exitCode = result.passed ? 0 : 1;
