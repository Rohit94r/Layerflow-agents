"use client";

// Web Scraper Room: "Ask before you scrape". 1) The client says what data they want in their own words. 2) The room asks a
// few questions (which details, where, how many, which websites, plus up to three questions about this request) with
// suggested answers. 3) One run searches the web, reads the pages and fills a new table with exactly those details.
// POST /teams/scraper/research/plan → /teams/scraper/research/start

import { ArrowRight, Check, Plus, Search, Sparkles, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { usePermissions } from "@/components/platform/kit";
import { Banner, Button, Card, CardHeader, Field, Input, Textarea } from "@/components/ui";
import { post } from "@/lib/api";
import { useAction } from "@/lib/hooks";

interface PlanQuestion {
  key: string;
  question: string;
  suggestions: string[];
  type: "fields" | "text" | "number" | "urls" | "choice";
}
interface PlanOut {
  request: string;
  name: string;
  fields: string[];
  queries: string[];
  questions: PlanQuestion[];
  source: "model" | "rules";
}
interface StartOut {
  run_id: string;
  dataset_id: string;
  dataset_name: string;
  queries: string[];
  fields: string[];
}

const EXAMPLES = [
  "Engineering colleges in Pune with fees, placements and contact details",
  "Hospitals in Mumbai with specialities and phone numbers",
  "Digital marketing agencies in Bangalore with services and email",
];

function Chip({ on, children, onClick }: { on: boolean; children: React.ReactNode; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[12.5px] transition-colors ${
        on ? "border-accent bg-accent/10 text-ink" : "border-line text-ink-2 hover:border-line-strong"
      }`}
    >
      {on ? <Check className="size-3" aria-hidden /> : null}
      {children}
    </button>
  );
}

export function ResearchIntake({ teamKey }: { teamKey: string }) {
  const router = useRouter();
  const perms = usePermissions();
  const [request, setRequest] = useState("");
  const [plan, setPlan] = useState<PlanOut | null>(null);
  const [fields, setFields] = useState<string[]>([]);
  const [custom, setCustom] = useState("");
  const [location, setLocation] = useState("");
  const [maxResults, setMaxResults] = useState("50");
  const [sites, setSites] = useState("");
  const [queries, setQueries] = useState("");
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [started, setStarted] = useState<StartOut | null>(null);

  const ask = useAction(() => post<PlanOut>("/teams/scraper/research/plan", { request }), {
    onSuccess: (p) => {
      setPlan(p);
      setFields(p.fields);
      setQueries(p.queries.join("\n"));
      setAnswers({});
      setStarted(null);
    },
  });
  const start = useAction(
    () =>
      post<StartOut>("/teams/scraper/research/start", {
        request,
        name: plan?.name ?? "",
        fields,
        location,
        max_results: Math.max(1, Math.min(500, Number(maxResults) || 50)),
        sites: sites.split(/\n|,/).map((s) => s.trim()).filter(Boolean),
        queries: queries.split("\n").map((s) => s.trim()).filter(Boolean),
        answers,
      }),
    {
      success: "Collecting started — watch the room",
      invalidate: [["teams"], ["datasets"]],
      onSuccess: (r) => {
        setStarted(r);
        router.replace(`/teams/${teamKey}?run=${r.run_id}`);
      },
    },
  );

  const extra = plan?.questions.filter((q) => q.type === "choice") ?? [];
  const toggle = (f: string) => setFields((cur) => (cur.includes(f) ? cur.filter((x) => x !== f) : [...cur, f]));
  const addCustom = () => {
    const v = custom.trim();
    if (v && !fields.some((f) => f.toLowerCase() === v.toLowerCase())) setFields([...fields, v]);
    setCustom("");
  };

  return (
    <Card>
      <CardHeader
        title={
          <span className="inline-flex items-center gap-2">
            <Search className="size-4 text-accent" aria-hidden /> What data do you want?
          </span>
        }
        subtitle="Say it in your own words. We ask a few questions first, then search the web and fill a table for you, each row with its source."
      />
      <div className="space-y-4 p-4">
        <div className="space-y-2">
          <Textarea
            value={request}
            onChange={(e) => setRequest(e.target.value)}
            rows={2}
            maxLength={500}
            placeholder="e.g. Engineering colleges in Pune with fees, placements and contact details"
          />
          <div className="flex flex-wrap items-center gap-2">
            {!plan
              ? EXAMPLES.map((ex) => (
                  <button key={ex} type="button" onClick={() => setRequest(ex)} className="rounded-full border border-dashed border-line px-2.5 py-1 text-[12px] text-muted hover:text-ink">
                    {ex}
                  </button>
                ))
              : null}
            <Button
              size="sm"
              variant={plan ? "secondary" : "primary"}
              icon={<Sparkles className="size-3.5" />}
              loading={ask.isPending}
              disabledReason={request.trim().length < 3 ? "Write what you want first" : perms.reason("agents.run")}
              onClick={() => ask.mutate(undefined)}
            >
              {ask.isPending ? "Thinking about your request…" : plan ? "Ask again" : "Next: a few questions"}
            </Button>
          </div>
        </div>

        {plan ? (
          <div className="space-y-4 rounded-xl border border-line bg-surface-2/50 p-4">
            <Field label="1. Which details do you want for each one?" hint="Tap to add or remove. Add your own below.">
              <div className="flex flex-wrap gap-1.5">
                {[...new Set([...plan.fields, ...fields])].map((f) => (
                  <Chip key={f} on={fields.includes(f)} onClick={() => toggle(f)}>
                    {f}
                  </Chip>
                ))}
              </div>
              <div className="mt-2 flex gap-2">
                <Input value={custom} onChange={(e) => setCustom(e.target.value)} onKeyDown={(e) => e.key === "Enter" && (e.preventDefault(), addCustom())} placeholder="Another detail, e.g. hostel fees" className="h-9" />
                <Button size="sm" variant="secondary" icon={<Plus className="size-3.5" />} onClick={addCustom}>
                  Add
                </Button>
              </div>
            </Field>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="2. Which city, state or country?">
                <Input value={location} onChange={(e) => setLocation(e.target.value)} placeholder="e.g. Pune" className="h-9" />
              </Field>
              <Field label="3. How many results, at most?">
                <div className="flex flex-wrap items-center gap-1.5">
                  {["25", "50", "100", "200"].map((n) => (
                    <Chip key={n} on={maxResults === n} onClick={() => setMaxResults(n)}>
                      {n}
                    </Chip>
                  ))}
                  <Input type="number" min={1} max={500} value={maxResults} onChange={(e) => setMaxResults(e.target.value)} className="h-8 w-20" />
                </div>
              </Field>
            </div>
            {extra.map((q, i) => (
              <Field key={q.key} label={`${4 + i}. ${q.question}`}>
                <div className="flex flex-wrap items-center gap-1.5">
                  {q.suggestions.map((s) => (
                    <Chip key={s} on={answers[q.key] === s} onClick={() => setAnswers({ ...answers, [q.key]: answers[q.key] === s ? "" : s })}>
                      {s}
                    </Chip>
                  ))}
                  <Input value={q.suggestions.includes(answers[q.key] ?? "") ? "" : (answers[q.key] ?? "")} onChange={(e) => setAnswers({ ...answers, [q.key]: e.target.value })} placeholder="or type your answer" className="h-8 w-48" />
                </div>
              </Field>
            ))}
            <Field label={`${4 + extra.length}. Any websites we should read? (optional)`} hint="One per line. Leave empty and we search the whole web.">
              <Textarea value={sites} onChange={(e) => setSites(e.target.value)} rows={2} placeholder="https://www.example-directory.com/colleges" />
            </Field>
            <Field label="We will search the web for" hint="One search per line. Your city and answers are added automatically.">
              <Textarea value={queries} onChange={(e) => setQueries(e.target.value)} rows={3} />
            </Field>
            <div className="flex flex-wrap items-center gap-3">
              <Button
                variant="primary"
                icon={<ArrowRight className="size-3.5" />}
                loading={start.isPending}
                disabledReason={!fields.length ? "Pick at least one detail" : perms.reason("agents.run")}
                onClick={() => start.mutate(undefined)}
              >
                Start collecting
              </Button>
              <button type="button" onClick={() => setPlan(null)} className="inline-flex items-center gap-1 text-[12.5px] text-muted hover:text-ink">
                <X className="size-3.5" aria-hidden /> Start over
              </button>
              <span className="text-[12px] text-muted">
                Reads public pages only, respects each website&apos;s robots.txt, and keeps the source of every row.
              </span>
            </div>
          </div>
        ) : null}

        {started ? (
          <Banner
            tone="ok"
            title="Collecting now"
            action={
              <Link href={`/datasets/${started.dataset_id}`}>
                <Button size="sm" variant="secondary">
                  Open the table
                </Button>
              </Link>
            }
          >
            Rows appear in <strong>{started.dataset_name}</strong> as pages are read: {started.fields.join(", ")}.
          </Banner>
        ) : null}
      </div>
    </Card>
  );
}
