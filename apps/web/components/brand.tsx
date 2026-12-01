/** The Aentazo mark (same drawing as public/brand/aentazo-mark.svg). The square takes the text colour of its
 * container; the letter takes the page background, so it works in light and dark themes. */
export function BrandMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden focusable="false">
      <rect width="32" height="32" rx="8" fill="currentColor" />
      <path d="M16 7.5 24.5 24.5h-4.1l-1.6-3.4h-5.6l-1.6 3.4H7.5L16 7.5Zm0 6.6-1.9 4.1h3.8L16 14.1Z" style={{ fill: "var(--bg)" }} />
    </svg>
  );
}
