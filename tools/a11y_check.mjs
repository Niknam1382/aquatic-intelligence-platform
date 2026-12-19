// Automated accessibility check with axe-core (WCAG 2.0/2.1/2.2 A+AA tags).
// Uses the same browser resolution as the other browser scripts:
// BROWSER_EXECUTABLE, then playwright-core's Chromium, then documented system paths.
import { existsSync, mkdirSync, writeFileSync } from "node:fs";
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
  join(process.cwd(), "docs", "reports", "artifacts", "a5-closure", "a11y"),
);
const forwardedProto = argValue("--forwarded-proto", "");
const paths = argValue(
  "--paths",
  "/fa/,/en/,/fa/catalog/,/fa/catalog/?q=shrimp,/fa/cart/,/fa/account/login/",
)
  .split(",")
  .map((item) => item.trim())
  .filter(Boolean);
const viewports = [390, 1440];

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

const browser = await chromium.launch({ executablePath, headless: true });
const browserVersion = browser.version();
try {
  for (const width of viewports) {
    for (const path of paths) {
      const context = await browser.newContext({
        viewport: { width, height: 900 },
        colorScheme: "light",
        reducedMotion: "no-preference",
        extraHTTPHeaders: forwardedProto ? { "X-Forwarded-Proto": forwardedProto } : {},
        ignoreHTTPSErrors: true,
      });
      const page = await context.newPage();
      const label = `${path}@${width}`;
      try {
        const response = await page.goto(`${baseUrl}${path}`, { waitUntil: "networkidle" });
        const status = response?.status() ?? 0;
        if (status !== 200) {
          failures.push(`${label}: expected 200, got ${status}`);
        }
        await page.evaluate(axe.source);
        const axeResult = await page.evaluate(async () => {
          const run = await window.axe.run(document, {
            runOnly: {
              type: "tag",
              values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"],
            },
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
        const serious = axeResult.violations.filter(
          (item) => item.impact === "critical" || item.impact === "serious",
        );
        if (serious.length > 0) {
          failures.push(`${label}: ${serious.map((item) => item.id).join(", ")}`);
        }
        results.push({
          path,
          viewport: width,
          status,
          violationCount: axeResult.violations.length,
          seriousViolationCount: serious.length,
          violations: axeResult.violations,
          passes: axeResult.passes,
          incomplete: axeResult.incomplete,
        });
      } catch (error) {
        failures.push(`${label}: ${String(error?.message || error)}`);
      } finally {
        await context.close();
      }
    }
  }
} finally {
  await browser.close();
}

const summary = {
  baseUrl,
  executablePath,
  browserVersion,
  playwrightVersion: "1.66.0",
  engine: "axe-core",
  axeVersion: axe.version,
  viewports,
  paths,
  results,
  failures,
  passed: failures.length === 0,
};
writeFileSync(join(outDir, "results-a11y.json"), JSON.stringify(summary, null, 2));
console.log(
  JSON.stringify(
    {
      passed: summary.passed,
      browserVersion,
      axeVersion: axe.version,
      pages: results.length,
      failures,
    },
    null,
    2,
  ),
);
process.exit(summary.passed ? 0 : 1);
