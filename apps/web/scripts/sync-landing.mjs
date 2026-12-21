// Copies the Anetazo AI landing page (anetazo/homepage) into the dashboard's public/landing folder.
//
//   pnpm --filter aentazo-web landing:sync      (or: node scripts/sync-landing.mjs from apps/web)
//
// The pages are copied byte for byte. The only change: the "Anetazo AI" logo opens the login at agents.layerflow.dev. proxy.ts serves these files at "/" to visitors without a session.
// Re-run this after editing the homepage (and after build_desktop.py regenerates the desktop page).
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const candidates = [
  process.argv[2],
  join(here, "../../../design/landing-source"),
  join(here, "../../../anetazo/homepage"), // legacy local-only location
].filter(Boolean);
const source = resolve(candidates.find((p) => {
  try { readFileSync(join(p, "anetazo_ai_homepage_graphite_emerald_desktop.html")); return true; } catch { return false; }
}) ?? candidates[1]);
const target = join(here, "../public/landing");

const LOGIN = "https://agents.layerflow.dev/login";

/** The only change to the page: the "Anetazo AI" logo opens the dashboard login instead of scrolling to the top. */
function logoToLogin(html, file, from) {
  const next = html.replace(from, (m) => m.replace(/href="#(?:m-)?top"/, `href="${LOGIN}"`));
  if (next === html) throw new Error(`${file}: the logo link changed; update scripts/sync-landing.mjs`);
  return next;
}

const pages = [
  {
    from: "anetazo_ai_homepage_graphite_emerald_desktop.html",
    to: "desktop.html",
    edit: (html, file) => logoToLogin(html, file, /<a href="#top" class="flex items-center gap-gutter-xs shrink-0" aria-label="Anetazo AI home">/),
  },
  {
    from: "anetazo_ai_homepage_graphite_emerald_mobile.html",
    to: "mobile.html",
    edit: (html, file) => logoToLogin(html, file, /<a href="#m-top" class="flex items-center gap-gutter-xs shrink-0">/),
  },
];

mkdirSync(target, { recursive: true });
for (const page of pages) {
  const html = readFileSync(join(source, page.from), "utf8");
  writeFileSync(join(target, page.to), page.edit(html, page.from));
  console.log(`landing: ${page.from} -> public/landing/${page.to}`);
}
