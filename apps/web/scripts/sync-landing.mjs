// Copies the Anetazo AI landing page (anetazo/homepage) into the dashboard's public/landing folder.
//
//   pnpm --filter aentazo-web landing:sync      (or: node scripts/sync-landing.mjs from apps/web)
//
// The pages are copied byte for byte. The only change is a "Sign in" link in each header, next to "Book a Demo",
// so a visitor can reach /login from the landing page. proxy.ts serves these files at "/" to visitors without a session.
// Re-run this after editing the homepage (and after build_desktop.py regenerates the desktop page).
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const source = resolve(process.argv[2] ?? join(here, "../../../anetazo/homepage"));
const target = join(here, "../public/landing");

/** Applies `edit` to the first <header>…</header> only, and fails loudly if the expected markup is gone. */
function editHeader(html, file, edit) {
  const start = html.indexOf("<header");
  const end = html.indexOf("</header>", start);
  if (start < 0 || end < 0) throw new Error(`${file}: no <header> found`);
  const header = html.slice(start, end);
  const next = edit(header);
  if (next === header) throw new Error(`${file}: the header markup changed; update scripts/sync-landing.mjs`);
  return html.slice(0, start) + next + html.slice(end);
}

const pages = [
  {
    from: "anetazo_ai_homepage_graphite_emerald_desktop.html",
    to: "desktop.html",
    // Wrap the header's "Book a Demo" link with a "Sign in" link, styled like the nav links.
    edit: (header) =>
      header.replace(
        /(\n\s*)(<a href="#book" data-book="Demo"[\s\S]*?<\/a>)/,
        (_m, indent, book) =>
          `${indent}<div class="shrink-0 flex items-center gap-gutter-lg">` +
          `${indent}  <a href="/login" class="font-label text-label-lg text-on-surface-variant hover:text-on-surface transition-colors">Sign in</a>` +
          `${indent}  ${book.replace(/\n/g, "\n  ")}` +
          `${indent}</div>`,
      ),
  },
  {
    from: "anetazo_ai_homepage_graphite_emerald_mobile.html",
    to: "mobile.html",
    // The mobile header already groups "Book a Demo" and the menu button: add "Sign in" in front of them.
    // Below 375px wide the words do not fit beside the other buttons, so a login icon stands in for them.
    edit: (header) =>
      header.replace(
        /(\n\s*)(<button type="button" data-book="Demo")/,
        (_m, indent, book) =>
          `${indent}<a href="/login" aria-label="Sign in" class="shrink-0 inline-flex items-center px-gutter-xs py-1.5 font-label text-label-lg text-on-surface-variant hover:text-on-surface transition-colors">` +
          `<span class="max-[374px]:hidden">Sign in</span>` +
          `<span class="material-symbols-outlined text-[20px] min-[375px]:hidden" aria-hidden="true">login</span></a>` +
          `${indent}${book}`,
      ),
  },
];

mkdirSync(target, { recursive: true });
for (const page of pages) {
  const html = readFileSync(join(source, page.from), "utf8");
  writeFileSync(join(target, page.to), editHeader(html, page.from, page.edit));
  console.log(`landing: ${page.from} -> public/landing/${page.to}`);
}
