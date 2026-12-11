"use client";

// Assets & Templates step: drag-and-drop upload of image templates (used in blogs, matched by file name) and blog
// templates (their structure and voice become the writers' style sample). Files are checked by the server.
import { CloudUpload, FileText, Loader2, Trash2 } from "lucide-react";
import { useRef, useState, type DragEvent } from "react";
import { cn } from "@/components/ui";
import { useDeleteAsset, useUploadAsset } from "@/lib/aentazo-api";
import type { WorkspaceAsset } from "@/lib/aentazo-types";
import { errorMessage } from "@/lib/api";

const ACCEPT = {
  image_template: { accept: "image/jpeg,image/png,image/webp", label: "Supports JPG, PNG, WebP" },
  blog_template: { accept: ".docx,.pdf,.html,.htm,.txt,.md", label: "Supports DOCX, PDF, HTML, TXT, MD" },
} as const;

function readBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result).split(",", 2)[1] ?? "");
    r.onerror = () => reject(r.error);
    r.readAsDataURL(file);
  });
}

export function AssetUploader({ kind, items, max, disabledReason }: { kind: WorkspaceAsset["kind"]; items: WorkspaceAsset[]; max: number; disabledReason?: string | null }) {
  const upload = useUploadAsset();
  const remove = useDeleteAsset();
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(0);
  const [errors, setErrors] = useState<string[]>([]);
  const room = Math.max(0, max - items.length);
  const blocked = disabledReason ?? (room === 0 ? `Up to ${max} files — remove one first` : null);

  const send = async (files: File[]) => {
    if (blocked) return;
    const take = files.slice(0, room);
    const errs: string[] = files.length > room ? [`Only ${room} more file(s) fit; the rest were left out.`] : [];
    setBusy(take.length);
    for (const f of take) {
      try {
        if (f.size > 5 * 1024 * 1024) throw new Error(`${f.name} is larger than 5 MB`);
        await upload.mutateAsync({ kind, filename: f.name, content_type: f.type, data_base64: await readBase64(f) });
      } catch (e) {
        errs.push(e instanceof Error && !("status" in e) ? e.message : errorMessage(e));
      }
      setBusy((n) => n - 1);
    }
    setErrors(errs);
  };

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    void send(Array.from(e.dataTransfer.files));
  };

  const shown = items.slice(0, 7);
  const extra = items.length - shown.length;

  return (
    <div>
      <div className="grid gap-3 md:grid-cols-[minmax(220px,300px)_1fr]">
        <button
          type="button"
          onClick={() => input.current?.click()}
          onDragOver={(e) => {
            e.preventDefault();
            setOver(true);
          }}
          onDragLeave={() => setOver(false)}
          onDrop={onDrop}
          disabled={Boolean(blocked)}
          title={blocked ?? undefined}
          className={cn(
            "flex min-h-[120px] flex-col items-center justify-center gap-1.5 rounded-xl border-2 border-dashed px-4 py-5 text-center transition-colors",
            over ? "border-accent bg-accent-soft" : "border-line-strong bg-surface-2/50 hover:border-accent/60",
            blocked && "cursor-not-allowed opacity-60",
          )}
        >
          {busy > 0 ? <Loader2 className="size-6 animate-spin text-accent" /> : <CloudUpload className="size-6 text-accent" />}
          <span className="text-[12.5px] text-ink">
            {busy > 0 ? `Uploading ${busy}…` : (
              <>
                Drag &amp; drop files here or <span className="font-medium text-accent underline">Browse</span>
              </>
            )}
          </span>
          <span className="text-[11px] text-muted">
            {ACCEPT[kind].label} · up to {max} files · {items.length}/{max} added
          </span>
        </button>
        <input
          ref={input}
          type="file"
          multiple
          accept={ACCEPT[kind].accept}
          className="hidden"
          onChange={(e) => {
            void send(Array.from(e.target.files ?? []));
            e.target.value = "";
          }}
        />
        {items.length ? (
          <div className="flex flex-wrap content-start gap-2">
            {shown.map((a) => (
              <div key={a.id} className="group relative size-[72px] overflow-hidden rounded-lg border border-line bg-surface" title={a.title ?? a.filename}>
                {kind === "image_template" && a.url ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img src={a.url} alt={a.filename} className="size-full object-cover" />
                ) : (
                  <div className="flex size-full flex-col items-center justify-center gap-1 p-1.5 text-center">
                    <FileText className="size-5 text-accent" />
                    <span className="line-clamp-2 text-[9.5px] leading-tight text-ink-2">{a.title || a.filename}</span>
                  </div>
                )}
                <button
                  type="button"
                  onClick={() => remove.mutate(a.id)}
                  className="absolute top-1 right-1 hidden rounded-md bg-black/60 p-1 text-white group-hover:block focus:block"
                  aria-label={`Remove ${a.filename}`}
                >
                  <Trash2 className="size-3" />
                </button>
              </div>
            ))}
            {extra > 0 ? (
              <div className="flex size-[72px] items-center justify-center rounded-lg border border-line bg-accent-soft text-[15px] font-semibold text-accent">+{extra}</div>
            ) : null}
          </div>
        ) : (
          <p className="self-center text-[12.5px] text-muted">Nothing uploaded yet.</p>
        )}
      </div>
      {errors.length ? (
        <ul className="mt-2 space-y-0.5 text-[12px] text-bad">
          {errors.map((e) => (
            <li key={e}>{e}</li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
