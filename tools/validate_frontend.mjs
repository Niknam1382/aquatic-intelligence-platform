import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative } from "node:path";

const root = process.cwd();
const failures = [];

function fail(message) {
  failures.push(message);
}

function walk(dir) {
  const files = [];
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) {
      files.push(...walk(full));
    } else {
      files.push(full);
    }
  }
  return files;
}

const cssPath = join(root, "static", "dist", "app.css");
const jsPath = join(root, "static", "dist", "app.js");
for (const [label, path] of [
  ["CSS bundle", cssPath],
  ["JS bundle", jsPath],
]) {
  if (!existsSync(path)) {
    fail(`${label} is missing: ${relative(root, path)}. Run npm run build.`);
  }
}

if (existsSync(cssPath)) {
  const css = readFileSync(cssPath, "utf8");
  if (css.length < 5000) fail("CSS bundle is unexpectedly small.");
  for (const token of ["--primary", "--bg", "prefers-color-scheme", "prefers-reduced-motion"]) {
    if (!css.includes(token)) fail(`CSS bundle is missing design/support token: ${token}`);
  }
}

if (existsSync(jsPath)) {
  const js = readFileSync(jsPath, "utf8");
  if (js.length < 5000) fail("JS bundle is unexpectedly small.");
  if (js.length > 400_000) fail("JS bundle exceeds the 400 KB budget.");
  for (const token of ["htmx", "Alpine"]) {
    if (!js.includes(token)) fail(`JS bundle does not contain ${token}.`);
  }
}

const templateFiles = walk(join(root, "templates")).filter((file) => file.endsWith(".html"));
for (const file of templateFiles) {
  const text = readFileSync(file, "utf8");
  const rel = relative(root, file);
  const inlineScripts = [...text.matchAll(/<script(?![^>]*\bsrc=)(?![^>]*type="application\/json")[^>]*>/gi)];
  if (inlineScripts.length > 0) fail(`${rel} contains an inline <script> (CSP-incompatible).`);
  if (/\son[a-z]+\s*=\s*["']/i.test(text)) fail(`${rel} contains an inline event handler attribute.`);
  if (/\sstyle\s*=\s*["']/i.test(text)) fail(`${rel} contains an inline style attribute.`);
  if (/https?:\/\/(?!www\.w3\.org)/i.test(text)) fail(`${rel} references a remote URL.`);
}

const envExample = join(root, ".env.example");
if (existsSync(envExample)) {
  const text = readFileSync(envExample, "utf8");
  if (!/replace-with-/.test(text)) fail(".env.example must use clear placeholders.");
}

if (failures.length > 0) {
  console.error("Frontend validation failed:");
  for (const message of failures) console.error("  - " + message);
  process.exit(1);
}
console.log(`Frontend validation passed (${templateFiles.length} templates, CSS and JS bundles checked).`);
