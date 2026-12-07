"use client";

import { useQueryClient } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Suspense, useEffect, useState, type FormEvent } from "react";
import { BrandMark } from "@/components/brand";
import { GoogleButton, OrDivider } from "@/components/google-button";
import { Button, Field, Input, Select } from "@/components/ui";
import { ApiError, errorMessage, get, post, setActiveWorkspace } from "@/lib/api";
import type { RegisterRequest } from "@/lib/platform-ops-types";
import type { Me } from "@/lib/types";
import { INDUSTRIES } from "@/lib/workspace";

const REGISTER_ROOMS: { key: string; name: string }[] = [
  { key: "seo", name: "SEO Room" },
  { key: "leads", name: "Lead Room" },
];

export default function RegisterPage() {
  const router = useRouter();
  const qc = useQueryClient();
  const [form, setForm] = useState<RegisterRequest>({ company: "", name: "", email: "", password: "", industry: "other", website: "" });
  const [rooms, setRooms] = useState<string[]>(["seo", "leads"]);
  const toggleRoom = (k: string) => setRooms((r) => (r.includes(k) ? r.filter((x) => x !== k) : [...r, k]));
  const [error, setError] = useState<string | null>(null);
  const [disabled, setDisabled] = useState(false);
  const [pending, setPending] = useState(false);
  const [google, setGoogle] = useState(false);
  useEffect(() => {
    get<{ google_enabled: boolean }>("/auth/setup").then((s) => setGoogle(s.google_enabled)).catch(() => {});
  }, []);
  const set = (k: keyof RegisterRequest) => (v: string) => setForm((f) => ({ ...f, [k]: v }));

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (form.password.length < 10) {
      setError("Use at least 10 characters for the password.");
      return;
    }
    setPending(true);
    setError(null);
    try {
      const body: RegisterRequest = { ...form, website: form.website || undefined, teams: rooms };
      const me = await post<Me>("/auth/register", body);
      setActiveWorkspace(me.tenant.slug);
      qc.clear();
      qc.setQueryData(["me"], me);
      router.replace("/?welcome=1");
    } catch (err) {
      if (err instanceof ApiError && (err.status === 404 || err.status === 403 || err.code === "signup_disabled")) setDisabled(true);
      else setError(errorMessage(err));
    } finally {
      setPending(false);
    }
  };

  return (
    <div className="bg-grid flex min-h-screen items-center justify-center px-4 py-10">
      <div className="w-full max-w-[460px]">
        <div className="mb-7 flex flex-col items-center text-center">
          <BrandMark className="mb-4 size-10 text-ink" />
          <h1 className="text-[22px] font-semibold tracking-tight text-ink">Create your workspace</h1>
          <p className="mt-1 text-[13.5px] text-ink-2">Onboard your website, then let the SEO and Lead rooms work for it.</p>
        </div>
        <div className="rounded-2xl border border-line bg-surface p-6 shadow-md">
          {disabled ? (
            <div className="space-y-4 text-center">
              <p className="text-[13.5px] text-ink-2">Sign-up is turned off on this Aentazo server. Ask your administrator for an invite.</p>
              <Link href="/login" className="inline-flex items-center gap-1.5 text-[13.5px] font-medium text-accent hover:underline">
                Back to sign in <ArrowRight className="size-4" />
              </Link>
            </div>
          ) : (
            <>
              {google ? (
                <Suspense fallback={null}>
                  <GoogleButton label="Sign up with Google" />
                  <OrDivider />
                </Suspense>
              ) : null}
              <form onSubmit={submit} className="space-y-4">
              <Field label="Company">
                <Input required value={form.company} onChange={(e) => set("company")(e.target.value)} placeholder="Acme Media" className="h-10" />
              </Field>
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label="Industry">
                  <Select value={form.industry} onChange={(e) => set("industry")(e.target.value)} className="h-10">
                    {INDUSTRIES.map((i) => (
                      <option key={i.value} value={i.value}>
                        {i.label}
                      </option>
                    ))}
                  </Select>
                </Field>
                <Field label="Website" hint="Optional">
                  <Input value={form.website} onChange={(e) => set("website")(e.target.value)} placeholder="acme.com" className="h-10" />
                </Field>
              </div>
              <Field label="Your name">
                <Input required autoComplete="name" value={form.name} onChange={(e) => set("name")(e.target.value)} className="h-10" />
              </Field>
              <Field label="Work email">
                <Input required type="email" autoComplete="username" value={form.email} onChange={(e) => set("email")(e.target.value)} className="h-10" />
              </Field>
              <Field label="Password" hint="At least 10 characters">
                <Input required type="password" autoComplete="new-password" minLength={10} value={form.password} onChange={(e) => set("password")(e.target.value)} className="h-10" />
              </Field>
              <fieldset>
                <legend className="mb-1.5 text-[13px] font-medium text-ink">Rooms to activate</legend>
                <div className="flex flex-wrap gap-2">
                  {REGISTER_ROOMS.map((r) => (
                    <label key={r.key} className="inline-flex cursor-pointer items-center gap-2 rounded-lg border border-line px-3 py-2 text-[13px] text-ink-2 hover:border-line-strong">
                      <input type="checkbox" checked={rooms.includes(r.key)} onChange={() => toggleRoom(r.key)} className="size-4 accent-[var(--accent-solid)]" />
                      {r.name}
                    </label>
                  ))}
                </div>
                <p className="mt-1.5 text-[12px] text-muted">Each room installs its agents with empty datasets. You can activate rooms later too.</p>
              </fieldset>
              {error ? (
                <p role="alert" className="rounded-lg bg-bad-soft px-3 py-2 text-[13px] text-bad">
                  {error}
                </p>
              ) : null}
              <Button type="submit" variant="primary" size="lg" loading={pending} className="w-full">
                Create workspace
              </Button>
            </form>
            </>
          )}
        </div>
        <p className="mt-6 text-center text-[13px] text-muted">
          Already have an account?{" "}
          <Link href="/login" className="font-medium text-accent hover:underline">
            Sign in
          </Link>
        </p>
      </div>
    </div>
  );
}
