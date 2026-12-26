// Copies the Anetazo AI page into the dashboard's public/landing folder, with only the files the page uses.
// proxy.ts serves it at "/" to visitors without a session.
//
//   pnpm --filter aentazo-web landing:sync      (or: node scripts/sync-landing.mjs [path/to/anetazo-website] from apps/web)
//
// Source: anetazo-website/ai.html in the anetazo repo (github.com/yassudicoder/anetazo), cloned into ./anetazo at the
// repository root (gitignored). It is the same page as https://anetazo.vercel.app/agents/improved, one responsive page
// for every device. It is copied as is, except for three changes so it works here:
//   1. its files load from /landing/assets/... (the page answers at "/", not next to its files);
//   2. links to the Anetazo group home page (index.html) open https://anetazo.vercel.app/;
//   3. the header logo opens the dashboard login at agents.layerflow.dev.
// Re-run this after the page changes in the anetazo repo.
import { cpSync, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join, posix, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const source = resolve(process.argv[2] ?? join(here, "../../../anetazo/anetazo-website"));
const target = join(here, "../public/landing");

const PAGE = "ai.html";
const BASE = "/landing/";
const HOME = "https://anetazo.vercel.app/";
const LOGIN = "https://agents.layerflow.dev/login";

let html = readFileSync(join(source, PAGE), "utf8");

// Every local file the page uses: assets/... in its src, href, srcset and poster attributes,
const files = new Set();
for (const m of html.matchAll(/(?<=["\s,])assets\/[^"\s,?#]+/g)) files.add(m[0]);
// plus what its stylesheets load (fonts, images, @import), resolved against each stylesheet.
const sheets = [...files].filter((f) => f.endsWith(".css"));
while (sheets.length) {
  const sheet = sheets.pop();
  const css = readFileSync(join(source, sheet), "utf8");
  for (const m of css.matchAll(/url\(\s*["']?([^"')]+)["']?\s*\)|@import\s+["']([^"']+)["']/g)) {
    const ref = (m[1] ?? m[2]).trim();
    if (/^(data:|https?:|\/\/|#)/.test(ref)) continue;
    const file = posix.normalize(posix.join(posix.dirname(sheet), ref.split(/[?#]/)[0]));
    if (files.has(file)) continue;
    files.add(file);
    if (file.endsWith(".css")) sheets.push(file);
  }
}

function edit(from, to, what) {
  const next = html.replace(from, to);
  if (next === html) throw new Error(`${PAGE}: ${what} not found; update scripts/sync-landing.mjs`);
  html = next;
}
edit(
  /href="index\.html" (class="brand w-nav-brand") aria-label="Anetazo group home page"/g,
  `href="${LOGIN}" $1 aria-label="Sign in to Anetazo AI"`,
  "the header logo link",
);
edit(/href="index\.html(#[^"]*)?"/g, (_, hash) => `href="${HOME}${hash ?? ""}"`, "the group home page links");
edit(/(?<=["\s,])assets\//g, `${BASE}assets/`, "the asset paths");

rmSync(target, { recursive: true, force: true });
for (const file of [...files].sort()) {
  const from = join(source, file);
  if (!existsSync(from)) throw new Error(`${PAGE} uses ${file}, which is missing from ${source}`);
  mkdirSync(dirname(join(target, file)), { recursive: true });
  cpSync(from, join(target, file));
}
writeFileSync(join(target, "index.html"), html);
console.log(`landing: ${PAGE} -> public/landing/index.html, plus ${files.size} files it uses`);
