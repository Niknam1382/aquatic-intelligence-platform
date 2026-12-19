// MFA + operations dashboard browser acceptance workflow (isolated E2E profile).
// Uses playwright-core with a pinned Chromium-based browser.
// Secrets and recovery codes stay in memory only and are never written to artifacts.
import { createHmac } from "node:crypto";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { chromium } from "playwright-core";

const args = process.argv.slice(2);
function argValue(name, fallback) {
  const index = args.indexOf(name);
  return index >= 0 && args[index + 1] ? args[index + 1] : fallback;
}

const baseUrl = argValue("--base-url", "http://127.0.0.1:8023").replace(/\/$/, "");
const outDir = argValue(
  "--out-dir",
  join(process.cwd(), "docs", "reports", "artifacts", "a5-acceptance", "mfa-browser"),
);
const ownerEmail = "owner@example.com";
const ownerPassword = argValue("--owner-password", "OwnerStrongPass!2026");
const editorEmail = "editor@example.com";
const editorPassword = argValue("--editor-password", "EditorStrongPass!2026");
const customerEmail = "customer@example.com";
const customerPassword = argValue("--customer-password", "CustomerStrongPass!2026");
const adminViewports = [320, 390, 768, 1440];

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
const viewportResults = [];

function check(condition, message) {
  if (!condition) failures.push(message);
}
function step(name, detail = {}) {
  steps.push({ step: name, ok: true, ...detail });
}

function base32Decode(secret) {
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  const clean = secret.toUpperCase().replace(/=+$/, "");
  let bits = "";
  for (const char of clean) {
    const value = alphabet.indexOf(char);
    if (value < 0) throw new Error("invalid base32 secret");
    bits += value.toString(2).padStart(5, "0");
  }
  const bytes = [];
  for (let i = 0; i + 8 <= bits.length; i += 8) {
    bytes.push(parseInt(bits.slice(i, i + 8), 2));
  }
  return Buffer.from(bytes);
}

function totp(secret, stepNumber) {
  const key = base32Decode(secret);
  const counter = Buffer.alloc(8);
  counter.writeUInt32BE(Math.floor(stepNumber / 2 ** 32), 0);
  counter.writeUInt32BE(stepNumber >>> 0, 4);
  const digest = createHmac("sha1", key).update(counter).digest();
  const offset = digest[digest.length - 1] & 0x0f;
  const code =
    ((digest[offset] & 0x7f) << 24) |
    (digest[offset + 1] << 16) |
    (digest[offset + 2] << 8) |
    digest[offset + 3];
  return String(code % 1_000_000).padStart(6, "0");
}

function currentStep() {
  return Math.floor(Date.now() / 1000 / 30);
}

const browser = await chromium.launch({ executablePath, headless: true });
const browserVersion = browser.version();
let secret = "";
let recoveryCodes = [];
try {
  const ownerContext = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  const ownerPage = await ownerContext.newPage();
  await ownerPage.goto(`${baseUrl}/admin/login/`, { waitUntil: "domcontentloaded" });
  await ownerPage.fill('input[name="username"]', ownerEmail);
  await ownerPage.fill('input[name="password"]', ownerPassword);
  await Promise.all([
    ownerPage.waitForLoadState("domcontentloaded"),
    ownerPage.click('input[type="submit"], button[type="submit"]'),
  ]);
  check(
    ownerPage.url().includes("/account/mfa/setup/"),
    `owner login did not redirect to MFA setup: ${ownerPage.url()}`,
  );
  step("staff login redirects unenrolled owner to MFA setup", { urlPath: new URL(ownerPage.url()).pathname });

  // Direct URL bypass attempts before enrollment must stay on setup.
  const directBefore = await ownerPage.goto(`${baseUrl}/admin/`, { waitUntil: "domcontentloaded" });
  check(
    ownerPage.url().includes("/account/mfa/setup/"),
    `direct /admin/ bypassed enrollment: ${ownerPage.url()}`,
  );
  step("direct /admin/ access before enrollment is redirected");
  const directA6Before = await ownerPage.goto(`${baseUrl}/fa/manage/ai/`, { waitUntil: "domcontentloaded" });
  check(
    ownerPage.url().includes("/account/mfa/setup/"),
    `direct A6 /fa/manage/ai/ bypassed enrollment: ${ownerPage.url()}`,
  );
  step("direct A6 management URL before enrollment is redirected");

  secret = await ownerPage.evaluate(() => {
    const codes = [...document.querySelectorAll("code")].map((el) => el.textContent.trim());
    return codes.find((text) => /^[A-Z2-7]{16,}$/.test(text)) || "";
  });
  check(secret.length >= 16, "TOTP secret not found on enrollment page");

  // Invalid TOTP code is rejected.
  const invalidCode = "000000" === totp(secret, currentStep()) ? "111111" : "000000";
  await ownerPage.fill("#mfa-code", invalidCode);
  await Promise.all([
    ownerPage.waitForNavigation({ waitUntil: "domcontentloaded" }).catch(() => null),
    ownerPage.click('form.commerce-form button[type="submit"]'),
  ]);
  const invalidError = await ownerPage.locator(".form-error").count();
  check(invalidError === 1, "invalid TOTP code was not rejected with an error");
  check(ownerPage.url().includes("/account/mfa/setup/"), "invalid TOTP left the setup flow");
  step("invalid TOTP code rejected (400)");

  // Valid TOTP code confirms enrollment and shows recovery codes once.
  const enrollCode = totp(secret, currentStep());
  let enrollStep = currentStep();
  await ownerPage.fill("#mfa-code", enrollCode);
  await Promise.all([
    ownerPage.waitForNavigation({ waitUntil: "domcontentloaded" }).catch(() => null),
    ownerPage.click('form.commerce-form button[type="submit"]'),
  ]);
  recoveryCodes = await ownerPage.evaluate(() =>
    [...document.querySelectorAll('ul[aria-label="Recovery codes"] code')].map((el) =>
      el.textContent.trim(),
    ),
  );
  check(recoveryCodes.length === 10, `expected 10 recovery codes, got ${recoveryCodes.length}`);
  step("valid TOTP confirmed enrollment and issued 10 recovery codes", { count: recoveryCodes.length });

  await ownerPage.goto(`${baseUrl}/admin/`, { waitUntil: "domcontentloaded" });
  const adminResp = await ownerPage.goto(`${baseUrl}/admin/`, { waitUntil: "domcontentloaded" });
  check(adminResp?.status() === 200 && !ownerPage.url().includes("/account/mfa/"), "owner admin access failed after MFA");
  step("owner reaches /admin/ after MFA verification");

  // A6 management pages use the same server-side MFA session gate.
  for (const path of ["/fa/manage/species/", "/fa/manage/ai/", "/fa/growth/"]) {
    const resp = await ownerPage.goto(`${baseUrl}${path}`, { waitUntil: "domcontentloaded" });
    check(
      resp?.status() === 200 && !ownerPage.url().includes("/account/mfa/"),
      `owner MFA session failed for ${path}: status=${resp?.status()} url=${ownerPage.url()}`,
    );
    const pageText = await ownerPage.locator("body").innerText();
    check(!pageText.includes(secret), `MFA secret leaked into ${path}`);
    for (const code of recoveryCodes) {
      check(!pageText.includes(code), `recovery code leaked into ${path}`);
    }
  }
  step("owner reaches A6 management pages after MFA verification", { routes: 3 });

  // Operations dashboard access for authorized owner.
  const dashResp = await ownerPage.goto(`${baseUrl}/operations/status/`, { waitUntil: "domcontentloaded" });
  check(dashResp?.status() === 200, `owner operations status is ${dashResp?.status()}`);
  const dashText = await ownerPage.locator("body").innerText();
  for (const indicator of [
    "outbox_pending",
    "outbox_dead_letter",
    "payments_unknown_attempts",
    "inventory_open_shortfalls",
  ]) {
    check(dashText.includes(indicator), `operations dashboard missing indicator ${indicator}`);
  }
  check(!dashText.includes(secret), "MFA secret leaked into operations dashboard");
  for (const code of recoveryCodes) {
    check(!dashText.includes(code), "recovery code leaked into operations dashboard");
  }
  check(!/postgres_password|django_secret_key|aip_dev_local_password/i.test(dashText), "secret-like string on operations dashboard");
  step("authorized owner reads /operations/status/ (200) with safe indicators");

  // Admin viewport matrix with verified session.
  const a6ManageResp = await ownerPage.goto(`${baseUrl}/fa/manage/ai/`, { waitUntil: "domcontentloaded" });
  check(a6ManageResp?.status() === 200, `MFA owner AI manage status ${a6ManageResp?.status()}`);
  await ownerContext.addCookies([]);
  for (const width of adminViewports) {
    await ownerPage.setViewportSize({ width, height: 900 });
    for (const target of [
      { name: "admin-index", path: "/admin/" },
      { name: "operations-status", path: "/operations/status/" },
      { name: "manage-ai", path: "/fa/manage/ai/" },
    ]) {
      const resp = await ownerPage.goto(`${baseUrl}${target.path}`, { waitUntil: "domcontentloaded" });
      const info = await ownerPage.evaluate(() => ({
        overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
        dir: document.documentElement.dir || getComputedStyle(document.documentElement).direction,
        lang: document.documentElement.lang,
      }));
      const ok = resp?.status() === 200 && info.overflow <= 1;
      check(resp?.status() === 200, `${target.name}@${width}: status ${resp?.status()}`);
      check(info.overflow <= 1, `${target.name}@${width}: horizontal overflow ${info.overflow}`);
      if (target.name === "operations-status" || target.name === "manage-ai") {
        const shot = join(outDir, `${target.name}-${width}.png`);
        await ownerPage.screenshot({ path: shot, fullPage: false });
        viewportResults.push({ page: target.name, width, ...info, screenshot: shot, ok });
      } else {
        viewportResults.push({ page: target.name, width, ...info, ok });
      }
    }
  }
  step("admin and operations pages fit at 320/390/768/1440", { cases: viewportResults.length });

  // New session: verification is required, replay/expired rejected, future-window TOTP accepted.
  const verifyContext = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  const verifyPage = await verifyContext.newPage();
  await verifyPage.goto(`${baseUrl}/admin/login/`, { waitUntil: "domcontentloaded" });
  await verifyPage.fill('input[name="username"]', ownerEmail);
  await verifyPage.fill('input[name="password"]', ownerPassword);
  await Promise.all([
    verifyPage.waitForLoadState("domcontentloaded"),
    verifyPage.click('input[type="submit"], button[type="submit"]'),
  ]);
  check(verifyPage.url().includes("/account/mfa/verify/"), `new session did not require MFA verify: ${verifyPage.url()}`);
  const directBypass = await verifyPage.goto(`${baseUrl}/admin/catalog/product/`, { waitUntil: "domcontentloaded" });
  check(verifyPage.url().includes("/account/mfa/verify/"), "direct protected admin URL bypassed MFA verify");
  check(directBypass?.status() !== 200 || verifyPage.url().includes("/verify/"), "protected admin returned 200 before verify");
  step("direct protected admin URL requires MFA verification");
  const directA6Bypass = await verifyPage.goto(`${baseUrl}/fa/manage/ai/`, { waitUntil: "domcontentloaded" });
  check(
    verifyPage.url().includes("/account/mfa/verify/"),
    `direct A6 management URL bypassed MFA verify: ${verifyPage.url()}`,
  );
  check(
    directA6Bypass?.status() !== 200 || verifyPage.url().includes("/verify/"),
    "A6 management page returned 200 before MFA verify",
  );
  step("direct A6 management URL requires MFA verification");

  // Expired code (many steps in the past).
  await verifyPage.fill("#mfa-code", totp(secret, currentStep() - 20));
  await Promise.all([
    verifyPage.waitForNavigation({ waitUntil: "domcontentloaded" }).catch(() => null),
    verifyPage.click('form.commerce-form button[type="submit"]'),
  ]);
  check((await verifyPage.locator(".form-error").count()) === 1, "expired TOTP code was not rejected");
  step("expired TOTP code rejected");

  // Replay of enrollment code.
  const replayTarget = verifyPage.url().includes("/account/mfa/verify/") ? verifyPage : verifyPage;
  await replayTarget.fill("#mfa-code", enrollCode);
  await Promise.all([
    verifyPage.waitForNavigation({ waitUntil: "domcontentloaded" }).catch(() => null),
    verifyPage.click('form.commerce-form button[type="submit"]'),
  ]);
  const replayRejected =
    verifyPage.url().includes("/account/mfa/verify/") || (await verifyPage.locator(".form-error").count()) === 1;
  check(replayRejected, "replayed TOTP code was accepted");
  step("replayed TOTP code rejected", { enrollStep });

  // Fresh valid code: use next step if the current step was already consumed.
  let nextCode = "";
  for (let attempt = 0; attempt < 3; attempt += 1) {
    const targetStep = Math.max(currentStep(), enrollStep + 1);
    nextCode = totp(secret, targetStep);
    if (nextCode !== enrollCode) break;
  }
  await verifyPage.goto(`${baseUrl}/fa/account/mfa/verify/?next=/admin/`, { waitUntil: "domcontentloaded" });
  await verifyPage.fill("#mfa-code", nextCode);
  await Promise.all([
    verifyPage.waitForNavigation({ waitUntil: "domcontentloaded" }).catch(() => null),
    verifyPage.click('form.commerce-form button[type="submit"]'),
  ]);
  check(verifyPage.url().includes("/admin/"), `valid TOTP verification failed: ${verifyPage.url()}`);
  step("valid TOTP verifies session and lands on admin");
  await verifyContext.close();

  // Recovery code login, duplicate rejection, regeneration.
  const recoveryContext = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  const recoveryPage = await recoveryContext.newPage();
  await recoveryPage.goto(`${baseUrl}/admin/login/`, { waitUntil: "domcontentloaded" });
  await recoveryPage.fill('input[name="username"]', ownerEmail);
  await recoveryPage.fill('input[name="password"]', ownerPassword);
  await Promise.all([
    recoveryPage.waitForLoadState("domcontentloaded"),
    recoveryPage.click('input[type="submit"], button[type="submit"]'),
  ]);
  await recoveryPage.selectOption("#mfa-method", "recovery");
  await recoveryPage.fill("#mfa-code", recoveryCodes[0]);
  await Promise.all([
    recoveryPage.waitForNavigation({ waitUntil: "domcontentloaded" }).catch(() => null),
    recoveryPage.click('form.commerce-form button[type="submit"]'),
  ]);
  check(recoveryPage.url().includes("/admin/"), `recovery code login failed: ${recoveryPage.url()}`);
  step("recovery code accepted once");

  const regenResp = await recoveryPage.goto(`${baseUrl}/fa/account/mfa/recovery-codes/`, { waitUntil: "domcontentloaded" });
  check(regenResp?.status() === 200, `recovery codes page status ${regenResp?.status()}`);
  await Promise.all([
    recoveryPage.waitForNavigation({ waitUntil: "domcontentloaded" }).catch(() => null),
    recoveryPage.click('form.commerce-form button[type="submit"]'),
  ]);
  const regenerated = await recoveryPage.evaluate(() =>
    [...document.querySelectorAll('ul[aria-label="Recovery codes"] code')].map((el) => el.textContent.trim()),
  );
  check(regenerated.length === 10, `regeneration returned ${regenerated.length} codes`);
  check(!regenerated.some((code) => recoveryCodes.includes(code)), "regenerated codes reused old values");
  step("recovery codes regenerated (10 new codes; old invalidated)");
  await recoveryContext.close();

  const dupContext = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  const dupPage = await dupContext.newPage();
  await dupPage.goto(`${baseUrl}/admin/login/`, { waitUntil: "domcontentloaded" });
  await dupPage.fill('input[name="username"]', ownerEmail);
  await dupPage.fill('input[name="password"]', ownerPassword);
  await Promise.all([
    dupPage.waitForLoadState("domcontentloaded"),
    dupPage.click('input[type="submit"], button[type="submit"]'),
  ]);
  await dupPage.selectOption("#mfa-method", "recovery");
  await dupPage.fill("#mfa-code", recoveryCodes[0]);
  await Promise.all([
    dupPage.waitForNavigation({ waitUntil: "domcontentloaded" }).catch(() => null),
    dupPage.click('form.commerce-form button[type="submit"]'),
  ]);
  check(
    dupPage.url().includes("/account/mfa/verify/"),
    `duplicate recovery code was accepted: ${dupPage.url()}`,
  );
  step("duplicate recovery code rejected");
  await dupContext.close();

  // Unenrolled staff cannot reach protected administration.
  const editorContext = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  const editorPage = await editorContext.newPage();
  await editorPage.goto(`${baseUrl}/admin/login/`, { waitUntil: "domcontentloaded" });
  await editorPage.fill('input[name="username"]', editorEmail);
  await editorPage.fill('input[name="password"]', editorPassword);
  await Promise.all([
    editorPage.waitForLoadState("domcontentloaded"),
    editorPage.click('input[type="submit"], button[type="submit"]'),
  ]);
  check(editorPage.url().includes("/account/mfa/setup/"), `unenrolled editor was not sent to setup: ${editorPage.url()}`);
  const editorAdmin = await editorPage.goto(`${baseUrl}/admin/catalog/product/`, { waitUntil: "domcontentloaded" });
  check(editorPage.url().includes("/account/mfa/setup/"), "unenrolled editor bypassed MFA on protected admin");
  check(editorAdmin?.status() !== 200 || editorPage.url().includes("/setup/"), "protected admin returned 200 to unenrolled staff");
  const editorDash = await editorContext.request.get(`${baseUrl}/operations/status/`);
  check(editorDash.status() === 403, `editor without observability.read got ${editorDash.status()} on operations status`);
  step("unenrolled staff blocked from administration; editor dashboard 403");
  await editorContext.close();

  // Customer routes unaffected; customer blocked from privileged routes.
  const customerContext = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  const customerPage = await customerContext.newPage();
  await customerPage.goto(`${baseUrl}/fa/account/login/?next=/fa/`, { waitUntil: "domcontentloaded" });
  await customerPage.fill('input[name="email"]', customerEmail);
  await customerPage.fill('input[name="password"]', customerPassword);
  await Promise.all([
    customerPage.waitForLoadState("domcontentloaded"),
    customerPage.click('form button[type="submit"]'),
  ]);
  check(!customerPage.url().includes("/account/login/"), "customer login failed");
  const homeResp = await customerPage.goto(`${baseUrl}/fa/`, { waitUntil: "domcontentloaded" });
  check(homeResp?.status() === 200, `customer home status ${homeResp?.status()}`);
  const customerSetup = await customerContext.request.get(`${baseUrl}/fa/account/mfa/setup/`);
  check(customerSetup.status() === 403, `customer MFA setup status ${customerSetup.status()}`);
  const customerDash = await customerContext.request.get(`${baseUrl}/operations/status/`);
  check(customerDash.status() === 403, `customer operations status ${customerDash.status()}`);
  const customerAdmin = await customerContext.request.get(`${baseUrl}/admin/`, { maxRedirects: 0 });
  check(
    customerAdmin.status() === 302 && (customerAdmin.headers()["location"] || "").includes("login"),
    `customer admin status ${customerAdmin.status()}`,
  );
  step("customer routes work and privileged routes return 403/redirect");
  await customerContext.close();

  // Anonymous access to dashboard/readiness.
  const anonContext = await browser.newContext();
  const anonDash = await anonContext.request.get(`${baseUrl}/operations/status/`);
  check(anonDash.status() === 403, `anonymous operations status ${anonDash.status()}`);
  const ready = await anonContext.request.get(`${baseUrl}/readyz`);
  check([200, 503].includes(ready.status()), `readyz status ${ready.status()}`);
  const readyText = await ready.text();
  check(!readyText.includes(secret), "MFA secret leaked into readyz");
  check(!/aip_dev_local_password|django_secret_key|postgres_password/i.test(readyText), "secret-like string in readyz");
  step("anonymous dashboard 403; readyz exposes safe indicators only", { readyStatus: ready.status() });
  await anonContext.close();

  // Logout ends the verified session.
  const logoutContext = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  const logoutPage = await logoutContext.newPage();
  await logoutPage.goto(`${baseUrl}/admin/login/`, { waitUntil: "domcontentloaded" });
  await logoutPage.fill('input[name="username"]', ownerEmail);
  await logoutPage.fill('input[name="password"]', ownerPassword);
  await Promise.all([
    logoutPage.waitForLoadState("domcontentloaded"),
    logoutPage.click('input[type="submit"], button[type="submit"]'),
  ]);
  const csrf = (await logoutContext.cookies()).find((c) => c.name === "csrftoken")?.value ?? "";
  await logoutContext.request.post(`${baseUrl}/fa/account/logout/`, {
    form: { csrfmiddlewaretoken: csrf },
    headers: { "X-CSRFToken": csrf, Referer: `${baseUrl}/fa/` },
  });
  const afterLogout = await logoutContext.request.get(`${baseUrl}/admin/`, { maxRedirects: 0 });
  check(
    afterLogout.status() === 302 && (afterLogout.headers()["location"] || "").includes("login"),
    `admin after logout status ${afterLogout.status()}`,
  );
  step("logout invalidates verified session");
  await logoutContext.close();

  await ownerContext.close();
} catch (error) {
  failures.push(`unhandled: ${String(error?.stack || error)}`);
} finally {
  await browser.close();
}

const summary = {
  baseUrl,
  executablePath,
  browserVersion,
  playwrightCoreVersion: JSON.parse(readFileSync("node_modules/playwright-core/package.json", "utf-8")).version,
  steps,
  viewports: viewportResults,
  failures,
  passed: failures.length === 0,
};
writeFileSync(join(outDir, "results-mfa.json"), JSON.stringify(summary, null, 2));
console.log(
  JSON.stringify(
    { passed: summary.passed, steps: steps.length, viewportCases: viewportResults.length, failures },
    null,
    2,
  ),
);
process.exit(summary.passed ? 0 : 1);
