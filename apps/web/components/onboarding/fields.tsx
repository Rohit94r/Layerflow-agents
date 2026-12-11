"use client";

// Building blocks of the onboarding wizard: chip editor, multi-choice chips, the brand kit preview and the list of
// fixes found on the site with the "copy prompt for your coding agent" button.
import { Check, Copy, ExternalLink, ImageIcon, Mail, MapPin, Phone, Plus, X } from "lucide-react";
import { useState, type KeyboardEvent } from "react";
import { Badge, Button, cn } from "@/components/ui";
import type { BrandKit, SiteFix } from "@/lib/aentazo-types";

/** Editable list of values: remove with ×, add with Enter or the + button. */
export function ChipEditor({ values, onChange, placeholder, hint }: { values: string[]; onChange: (v: string[]) => void; placeholder: string; hint?: string }) {
  const [draft, setDraft] = useState("");
  const add = () => {
    const v = draft.trim();
    if (v && !values.includes(v)) onChange([...values, v]);
    setDraft("");
  };
  const onKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter" && draft.trim()) {
      e.preventDefault();
      e.stopPropagation();
      add();
    }
  };
  return (
    <div>
      <div className="flex min-h-11 flex-wrap items-center gap-1.5 rounded-lg border border-line-strong bg-surface p-1.5">
        {values.map((v) => (
          <span key={v} className="chip" data-active="true">
            {v}
            <button type="button" onClick={() => onChange(values.filter((x) => x !== v))} className="rounded-full opacity-70 hover:opacity-100" aria-label={`Remove ${v}`}>
              <X className="size-3" />
            </button>
          </span>
        ))}
        <input
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={onKey}
          onBlur={add}
          placeholder={placeholder}
          aria-label={placeholder}
          className="h-8 min-w-[160px] flex-1 bg-transparent px-1.5 text-[13.5px] text-ink placeholder:text-muted focus:outline-none"
        />
      </div>
      {hint ? <p className="mt-1.5 text-xs text-muted">{hint}</p> : null}
    </div>
  );
}

/** Pick any number of options; extra values can be typed in. */
export function MultiChoice({ options, values, onChange, allowOther = true }: { options: string[]; values: string[]; onChange: (v: string[]) => void; allowOther?: boolean }) {
  const [draft, setDraft] = useState("");
  const toggle = (o: string) => onChange(values.includes(o) ? values.filter((x) => x !== o) : [...values, o]);
  const extras = values.filter((v) => !options.includes(v));
  const addOther = () => {
    const v = draft.trim();
    if (v && !values.includes(v)) onChange([...values, v]);
    setDraft("");
  };
  return (
    <div>
      <div className="flex flex-wrap gap-2">
        {[...options, ...extras].map((o) => {
          const on = values.includes(o);
          return (
            <button
              key={o}
              type="button"
              aria-pressed={on}
              onClick={() => toggle(o)}
              className={cn(
                "inline-flex items-center gap-1.5 rounded-full border px-3.5 py-1.5 text-[13px] transition-colors",
                on ? "border-accent bg-accent-soft font-medium text-ink" : "border-line bg-surface text-ink-2 hover:border-line-strong",
              )}
            >
              {on ? <Check className="size-3.5" strokeWidth={3} /> : null}
              {o}
            </button>
          );
        })}
      </div>
      {allowOther ? (
        <div className="mt-3 flex max-w-md items-center gap-2">
          <input
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && draft.trim()) {
                e.preventDefault();
                e.stopPropagation();
                addOther();
              }
            }}
            placeholder="Something else? Type it"
            className="h-9 flex-1 rounded-lg border border-line-strong bg-surface px-3 text-[13px] text-ink placeholder:text-muted focus:outline-none"
          />
          <Button size="sm" variant="secondary" icon={<Plus className="size-3.5" />} onClick={addOther} disabledReason={!draft.trim() ? "Type a value first" : null}>
            Add
          </Button>
        </div>
      ) : null}
    </div>
  );
}

const GENERIC_FONTS = new Set(["arial", "helvetica", "sans-serif", "serif", "system-ui"]);

export function BrandKitPreview({ kit, imagesFound }: { kit: BrandKit | null | undefined; imagesFound?: number }) {
  if (!kit) return <p className="text-[13px] text-muted">No brand details could be read from the site.</p>;
  const font = kit.fonts.heading;
  const googleFont = font && !GENERIC_FONTS.has(font.toLowerCase()) && kit.fonts.google_fonts.includes(font);
  const c = kit.contacts;
  return (
    <div className="space-y-4">
      {googleFont ? (
        // eslint-disable-next-line @next/next/no-page-custom-font
        <link rel="stylesheet" href={`https://fonts.googleapis.com/css2?family=${encodeURIComponent(font)}:wght@600&display=swap`} />
      ) : null}
      <div className="grid gap-4 sm:grid-cols-3">
        <div>
          <p className="text-[11px] font-semibold tracking-wider text-muted uppercase">Colours</p>
          <div className="mt-2 flex flex-wrap gap-2">
            {kit.colors.palette.length ? (
              kit.colors.palette.map((hex) => (
                <span key={hex} className="flex flex-col items-center gap-1">
                  <span className="size-9 rounded-lg border border-line shadow-sm" style={{ background: hex }} title={hex} />
                  <span className="font-mono text-[10.5px] text-muted">{hex}</span>
                </span>
              ))
            ) : (
              <span className="text-[13px] text-muted">not found</span>
            )}
          </div>
        </div>
        <div>
          <p className="text-[11px] font-semibold tracking-wider text-muted uppercase">Font</p>
          {font ? (
            <p className="mt-2 text-[22px] leading-tight text-ink" style={googleFont ? { fontFamily: `'${font}', sans-serif` } : undefined}>
              {font}
            </p>
          ) : (
            <p className="mt-2 text-[13px] text-muted">not found</p>
          )}
          {kit.fonts.body && kit.fonts.body !== font ? <p className="text-[12px] text-muted">Body text: {kit.fonts.body}</p> : null}
        </div>
        <div>
          <p className="text-[11px] font-semibold tracking-wider text-muted uppercase">Logo</p>
          {kit.logo.url ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={kit.logo.url} alt="Logo found on your site" className="mt-2 max-h-14 max-w-[180px] rounded border border-line bg-white object-contain p-1" />
          ) : (
            <p className="mt-2 text-[13px] text-muted">not found</p>
          )}
        </div>
      </div>
      <div className="grid gap-2 text-[13px] text-ink-2 sm:grid-cols-2">
        {c.emails.slice(0, 3).map((e) => (
          <span key={e.value} className="inline-flex items-center gap-1.5"><Mail className="size-3.5 text-muted" /> {e.value}</span>
        ))}
        {c.phones.slice(0, 3).map((p) => (
          <span key={p.value} className="inline-flex items-center gap-1.5"><Phone className="size-3.5 text-muted" /> {p.value}</span>
        ))}
        {c.address ? (
          <span className="inline-flex items-center gap-1.5 sm:col-span-2">
            <MapPin className="size-3.5 shrink-0 text-muted" />
            {c.address.text ?? Object.entries(c.address).filter(([k]) => k !== "found_on").map(([, v]) => v).join(", ")}
          </span>
        ) : null}
        {typeof imagesFound === "number" ? (
          <span className="inline-flex items-center gap-1.5"><ImageIcon className="size-3.5 text-muted" /> {imagesFound} photo{imagesFound === 1 ? "" : "s"} of your own (used first in blogs)</span>
        ) : null}
      </div>
      {Object.keys(c.socials).length ? (
        <div className="flex flex-wrap gap-1.5">
          {Object.entries(c.socials).map(([name, url]) => (
            <a key={name} href={url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-[12.5px] text-ink-2 hover:text-accent">
              <Badge>{name}</Badge>
              <ExternalLink className="size-3" />
            </a>
          ))}
        </div>
      ) : null}
    </div>
  );
}

const SEV_TONE = { critical: "bad", major: "warn", minor: "neutral" } as const;

export function CopyPromptButton({ prompt }: { prompt: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <Button
      variant="primary"
      size="lg"
      icon={copied ? <Check className="size-4" /> : <Copy className="size-4" />}
      disabledReason={!prompt ? "No prompt to copy" : null}
      onClick={async () => {
        await navigator.clipboard.writeText(prompt);
        setCopied(true);
        window.setTimeout(() => setCopied(false), 2500);
      }}
    >
      {copied ? "Copied — paste it into your coding agent" : "Copy prompt for your coding agent"}
    </Button>
  );
}

export function FixList({ fixes }: { fixes: SiteFix[] }) {
  return (
    <ul className="max-h-[340px] divide-y divide-line overflow-auto rounded-xl border border-line">
      {fixes.map((p) => (
        <li key={p.url} className="px-4 py-3">
          <a href={p.url} target="_blank" rel="noopener noreferrer" className="inline-flex max-w-full items-center gap-1 text-[13px] font-medium text-ink hover:text-accent">
            <span className="truncate">{p.title || p.url}</span>
            <ExternalLink className="size-3 shrink-0" />
          </a>
          <ul className="mt-1.5 space-y-1">
            {p.findings.map((f, i) => (
              <li key={`${f.check}-${i}`} className="text-[12.5px] text-ink-2">
                <Badge tone={SEV_TONE[f.severity] ?? "neutral"}>{f.severity}</Badge> <span className="font-medium text-ink">{f.label}</span>: {f.fix}
                <span className="block pl-1 text-[12px] text-muted">Now: {f.evidence}</span>
              </li>
            ))}
          </ul>
        </li>
      ))}
    </ul>
  );
}

/** One-click suggestions that add to a chip list (values already added are hidden). */
export function SuggestChips({ label = "Suggestions", options, values, onAdd }: { label?: string; options: string[]; values: string[]; onAdd: (v: string) => void }) {
  const left = options.filter((o) => !values.some((v) => v.toLowerCase() === o.toLowerCase()));
  if (!left.length) return null;
  return (
    <div className="mt-2 flex flex-wrap items-center gap-1.5">
      <span className="text-[11.5px] text-muted">{label}:</span>
      {left.slice(0, 10).map((o) => (
        <button
          key={o}
          type="button"
          onClick={() => onAdd(o)}
          className="inline-flex items-center gap-1 rounded-full border border-dashed border-line-strong px-2.5 py-0.5 text-[12px] text-ink-2 hover:border-accent hover:text-accent"
        >
          <Plus className="size-3" />
          {o}
        </button>
      ))}
    </div>
  );
}
