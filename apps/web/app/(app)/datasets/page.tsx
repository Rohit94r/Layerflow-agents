"use client";

import { useQuery } from "@tanstack/react-query";
import { Database, Download, Globe, Plus, Upload } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Banner, Button, Card, Dialog, Field, Input, PageHeader, QueryView, Select, Skeleton, Textarea, Toggle, td, th } from "@/components/ui";
import { Empty, FilterChips, Kpi, SearchInput, usePermissions } from "@/components/platform/kit";
import { fromDrafts, newDraft, schemaError, SchemaEditor, toKey, type FieldDraft } from "@/components/platform/dataset-schema";
import { activeWorkspace, apiUrl, get, post } from "@/lib/api";
import { ago, dateTime, num } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import { ExportMenu } from "@/components/platform/dataset-export";
import type { Dataset, DatasetWrite } from "@/lib/platform-types";

type Group = { key: string; name: string; color: string; items: Dataset[] };
const OWN = "__own";

export default function DatasetsPage() {
  const { can, reason } = usePermissions();
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const [room, setRoom] = useState<string>("all");
  const query = useQuery({ queryKey: ["datasets"], queryFn: () => get<{ items: Dataset[] }>("/datasets"), select: (d) => d.items });
  const denied = reason("data.edit");

  const newButton = (
    <Button variant="primary" icon={<Plus className="size-3.5" />} onClick={() => setOpen(true)} disabledReason={denied}>
      New dataset
    </Button>
  );

  return (
    <div className="w-full max-w-none">
      <PageHeader
        title="Datasets"
        subtitle="Everything your rooms collected, room by room: which agent fills each dataset, how many rows, where they came from and when. Export to Excel, CSV or JSON; import to add or update rows."
        actions={newButton}
      />

      <QueryView
        query={query}
        skeleton={<Skeleton className="h-72 rounded-xl" />}
        isEmpty={(d) => d.length === 0}
        empty={<Empty icon={<Database />} title="No datasets yet" body="Switch on a room (SEO, Leads, Scraper…) and its datasets appear here, empty until the agents fill them from real runs." action={can("data.edit") ? newButton : undefined} />}
      >
        {(items) => {
          const groups = new Map<string, Group>();
          for (const d of items) {
            const k = d.room?.key ?? OWN;
            if (!groups.has(k)) groups.set(k, { key: k, name: d.room?.name ?? "Your own datasets", color: d.room?.color ?? "#64748b", items: [] });
            groups.get(k)!.items.push(d);
          }
          // SEO first (the flagship room), then other rooms, own datasets last.
          const ordered = [...groups.values()].sort((a, b) => (a.key === "seo" ? -1 : b.key === "seo" ? 1 : a.key === OWN ? 1 : b.key === OWN ? -1 : a.name.localeCompare(b.name)));
          const q = search.trim().toLowerCase();
          const match = (d: Dataset) =>
            !q || [d.name, d.slug, d.description, ...(d.agents ?? []).map((a) => a.name), ...(d.sources ?? []).map((s) => s.host)].some((t) => t.toLowerCase().includes(q));
          const shown = ordered.filter((g) => room === "all" || g.key === room).map((g) => ({ ...g, items: g.items.filter(match) })).filter((g) => g.items.length);
          const total = items.reduce((n, d) => n + d.record_count, 0);
          const filled = items.filter((d) => d.record_count > 0).length;
          const latest = items.map((d) => d.last_record_at).filter(Boolean).sort().at(-1) ?? null;
          return (
            <div className="space-y-5">
              <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                <Kpi label="Datasets" value={num(items.length)} hint={`${groups.size} room${groups.size === 1 ? "" : "s"}`} />
                <Kpi label="Rows collected" value={num(total)} tone="accent" />
                <Kpi label="Datasets with data" value={`${filled} / ${items.length}`} hint={filled < items.length ? "The rest fill on the next runs" : "All filled"} />
                <Kpi label="Last new data" value={latest ? ago(latest) : "—"} hint={latest ? dateTime(latest) : "Nothing collected yet"} />
              </div>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <FilterChips<string>
                  value={room}
                  onChange={setRoom}
                  options={[{ value: "all", label: "All rooms", count: items.length }, ...ordered.map((g) => ({ value: g.key, label: g.name, count: g.items.length }))]}
                />
                <SearchInput value={search} onChange={setSearch} placeholder="Search datasets, agents, websites…" className="w-72" />
              </div>
              {shown.length === 0 ? <p className="py-10 text-center text-[13px] text-muted">Nothing matches your search.</p> : null}
              {shown.map((g) => (
                <Card key={g.key} className="overflow-hidden">
                  <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-3.5">
                    <div className="flex items-center gap-2.5">
                      <span className="size-2.5 rounded-full" style={{ background: g.color }} aria-hidden />
                      <p className="text-[15px] font-semibold text-ink">{g.name}</p>
                      <span className="text-[12.5px] text-muted">
                        {g.items.length} dataset{g.items.length === 1 ? "" : "s"} · {num(g.items.reduce((n, d) => n + d.record_count, 0))} rows
                      </span>
                    </div>
                    {g.key !== OWN ? (
                      <span className="flex items-center gap-2">
                        <Link href={`/teams/${g.key}`} className="text-[12.5px] text-ink-2 hover:text-ink hover:underline">
                          Open room
                        </Link>
                        <a href={apiUrl(`/teams/${g.key}/export.xlsx`, { workspace: activeWorkspace() ?? undefined })} download>
                          <Button size="xs" variant="secondary" icon={<Download className="size-3" />}>
                            Whole room (Excel)
                          </Button>
                        </a>
                      </span>
                    ) : null}
                  </div>
                  <div className="overflow-x-auto">
                    <table className="w-full text-[13px]">
                      <thead>
                        <tr className="bg-surface-2">
                          <th className={th}>Dataset</th>
                          <th className={th}>Filled by</th>
                          <th className={`${th} text-right`}>Rows</th>
                          <th className={th}>Scraped from</th>
                          <th className={th}>Last new data</th>
                          <th className={th} />
                        </tr>
                      </thead>
                      <tbody>
                        {g.items.map((d) => (
                          <DatasetRow key={d.id} d={d} canEdit={!denied} />
                        ))}
                      </tbody>
                    </table>
                  </div>
                </Card>
              ))}
            </div>
          );
        }}
      </QueryView>

      <NewDatasetDialog open={open} onClose={() => setOpen(false)} />
    </div>
  );
}

function DatasetRow({ d, canEdit }: { d: Dataset; canEdit: boolean }) {
  const router = useRouter();
  return (
    <tr className="border-t border-line align-top hover:bg-surface-2/50">
      <td className={td}>
        <Link href={`/datasets/${d.id}`} className="font-medium text-ink hover:text-accent hover:underline">
          {d.name}
        </Link>
        {d.public ? (
          <span className="ml-2 inline-flex items-center gap-1 rounded-full bg-ok-soft px-1.5 py-[1px] text-[10.5px] font-medium text-ok">
            <Globe className="size-2.5" aria-hidden /> Public
          </span>
        ) : null}
        <span className="mt-0.5 block max-w-[420px] text-[12px] leading-snug text-muted">{d.description || `${d.fields.length} fields`}</span>
      </td>
      <td className={td}>
        {d.agents?.length ? (
          <span className="flex flex-col gap-0.5">
            {d.agents.slice(0, 3).map((a) => (
              <Link key={a.id} href={`/agents/${a.id}`} className="text-[12.5px] text-ink-2 hover:text-ink hover:underline">
                {a.name}
              </Link>
            ))}
            {d.agents.length > 3 ? <span className="text-[11.5px] text-muted">+{d.agents.length - 3} more</span> : null}
          </span>
        ) : (
          <span className="text-[12px] text-muted">You (by hand or import)</span>
        )}
      </td>
      <td className={`${td} text-right font-semibold tabular text-ink`}>{num(d.record_count)}</td>
      <td className={td}>
        {d.sources?.length ? (
          <span className="flex flex-col gap-0.5 text-[12px] text-ink-2">
            {d.sources.slice(0, 2).map((s) => (
              <span key={s.host}>
                {s.host} <span className="text-muted">({num(s.records)})</span>
              </span>
            ))}
            {(d.source_count ?? 0) > 2 ? <span className="text-[11.5px] text-muted">+{(d.source_count ?? 0) - 2} more sites</span> : null}
          </span>
        ) : (
          <span className="text-[12px] text-muted">{d.record_count ? "Built by the agents" : "—"}</span>
        )}
      </td>
      <td className={td}>
        {d.last_record_at ? (
          <span className="text-[12.5px] text-ink-2" title={dateTime(d.last_record_at)}>
            {dateTime(d.last_record_at, "d MMM, HH:mm")}
            <span className="block text-[11.5px] text-muted">{ago(d.last_record_at)}</span>
          </span>
        ) : (
          <span className="text-[12px] text-muted">Empty until the next run</span>
        )}
      </td>
      <td className={`${td} text-right whitespace-nowrap`}>
        <span className="inline-flex items-center gap-1.5">
          <Button size="xs" variant="ghost" icon={<Upload className="size-3" />} disabledReason={canEdit ? null : "You can't edit data"} onClick={() => router.push(`/datasets/${d.id}?import=1`)}>
            Import
          </Button>
          <ExportMenu id={d.id} />
        </span>
      </td>
    </tr>
  );
}

const STARTER = (): FieldDraft[] => [newDraft({ key: "name", label: "Name", type: "text" })];

function NewDatasetDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const router = useRouter();
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [description, setDescription] = useState("");
  const [fields, setFields] = useState<FieldDraft[]>(STARTER);
  const [keyField, setKeyField] = useState("name");
  const [isPublic, setIsPublic] = useState(false);
  const [touched, setTouched] = useState(false);

  const reset = () => {
    setName("");
    setSlug("");
    setDescription("");
    setFields(STARTER());
    setKeyField("name");
    setIsPublic(false);
    setTouched(false);
  };

  const keys = fields.map((f) => f.key).filter(Boolean);
  const effectiveKey = keys.includes(keyField) ? keyField : (keys[0] ?? "");
  const error = !name.trim() ? "Give the dataset a name" : schemaError(fields, effectiveKey);

  const create = useAction((body: DatasetWrite) => post<Dataset>("/datasets", body), {
    success: (d) => `${d.name} created`,
    invalidate: [["datasets"]],
    onSuccess: (d) => {
      onClose();
      reset();
      router.push(`/datasets/${d.id}`);
    },
  });

  const submit = () => {
    setTouched(true);
    if (error) return;
    create.mutate({ name: name.trim(), slug: slug.trim() || undefined, description: description.trim(), fields: fromDrafts(fields), key_field: effectiveKey, public: isPublic });
  };

  return (
    <Dialog
      open={open}
      onClose={onClose}
      size="lg"
      title="New dataset"
      description="Define the fields once. Agents, imports and the API all write records in this shape."
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={create.isPending} onClick={submit}>
            Create dataset
          </Button>
        </>
      }
    >
      <div className="space-y-3.5">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Name">
            <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Engineering colleges" />
          </Field>
          <Field label="Slug" hint="Used in the public API URL.">
            <Input value={slug} onChange={(e) => setSlug(e.target.value)} placeholder={toKey(name).replace(/_/g, "-") || "engineering-colleges"} className="font-mono text-[12px]" />
          </Field>
        </div>
        <Field label="Description">
          <Textarea rows={2} value={description} onChange={(e) => setDescription(e.target.value)} placeholder="What's in it, where it comes from, how fresh it is." />
        </Field>

        <div>
          <p className="mb-2 text-xs font-medium text-ink-2">Fields</p>
          <SchemaEditor value={fields} onChange={setFields} />
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Key field" hint="Uniquely identifies a record; imports update records with the same key.">
            <Select value={effectiveKey} onChange={(e) => setKeyField(e.target.value)}>
              {fields
                .filter((f) => f.key)
                .map((f) => (
                  <option key={f._id} value={f.key}>
                    {f.label || f.key}
                  </option>
                ))}
            </Select>
          </Field>
          <div className="flex items-start justify-between gap-3 rounded-lg border border-line px-3 py-2.5">
            <div>
              <p className="text-[13px] font-medium text-ink">Public</p>
              <p className="text-xs text-muted">Readable with an API key on your website.</p>
            </div>
            <Toggle checked={isPublic} onChange={setIsPublic} label="Public dataset" />
          </div>
        </div>

        {touched && error ? (
          <Banner tone="bad" title="Can't create yet">
            {error}
          </Banner>
        ) : null}
      </div>
    </Dialog>
  );
}
