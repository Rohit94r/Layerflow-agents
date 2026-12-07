"use client";

import { useQueryClient } from "@tanstack/react-query";
import { WifiOff } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState, type FormEvent } from "react";
import { BrandMark } from "@/components/brand";
import { GoogleButton, OrDivider, oauthErrorMessage } from "@/components/google-button";
import { Button, Field, Input } from "@/components/ui";
import { ApiError, api, errorMessage, get, post } from "@/lib/api";
import type { Me } from "@/lib/types";

function useAfterSignIn() {
  const router = useRouter();
  const params = useSearchParams();
  const qc = useQueryClient();
  return async () => {
    qc.setQueryData(["me"], undefined);
    await qc.invalidateQueries({ queryKey: ["me"] });
    const next = params.get("next");
    router.replace(next && next.startsWith("/") && !next.startsWith("//") ? next : "/");
  };
}

function SignInForm() {
  const afterSignIn = useAfterSignIn();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setPending(true);
    setError(null);
    try {
      const me = await post<Omit<Me, "provider">>("/auth/login", { email, password });
      await afterSignIn();
      void me;
    } catch (err) {
      setError(err instanceof ApiError && err.code === "rate_limited" ? "Too many attempts. Wait a few minutes and try again." : errorMessage(err));
    } finally {
      setPending(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-4" aria-describedby={error ? "login-error" : undefined}>
      <Field label="Email">
        <Input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} className="h-10" />
      </Field>
      <Field label="Password">
        <Input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} className="h-10" />
      </Field>
      {error ? (
        <p id="login-error" role="alert" className="rounded-md bg-bad-soft px-3 py-2 text-[13px] text-bad">
          {error}
        </p>
      ) : null}
      <Button type="submit" variant="primary" size="md" loading={pending} className="w-full">
        Sign in
      </Button>
    </form>
  );
}

function CreateAdminForm() {
  const afterSignIn = useAfterSignIn();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (password.length < 10) {
      setError("Use at least 10 characters for the password.");
      return;
    }
    if (password !== confirm) {
      setError("Passwords do not match.");
      return;
    }
    setPending(true);
    setError(null);
    try {
      const me = await post<Omit<Me, "provider">>("/auth/setup", { name: name || undefined, email, password });
      await afterSignIn();
      void me;
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setPending(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-4" aria-describedby={error ? "setup-error" : undefined}>
      <p className="text-[13px] text-muted">
        First run — this creates the owner account for this instance. There is no other account yet.
      </p>
      <Field label="Your name">
        <Input type="text" autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} className="h-10" placeholder="Optional" />
      </Field>
      <Field label="Email">
        <Input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} className="h-10" />
      </Field>
      <Field label="Password" hint="At least 10 characters">
        <Input type="password" autoComplete="new-password" required minLength={10} value={password} onChange={(e) => setPassword(e.target.value)} className="h-10" />
      </Field>
      <Field label="Confirm password">
        <Input type="password" autoComplete="new-password" required minLength={10} value={confirm} onChange={(e) => setConfirm(e.target.value)} className="h-10" />
      </Field>
      {error ? (
        <p id="setup-error" role="alert" className="rounded-md bg-bad-soft px-3 py-2 text-[13px] text-bad">
          {error}
        </p>
      ) : null}
      <Button type="submit" variant="primary" size="md" loading={pending} className="w-full">
        Create account
      </Button>
    </form>
  );
}

function AuthForm({ onUnreachable }: { onUnreachable: () => void }) {
  const [needsSetup, setNeedsSetup] = useState<boolean | null>(null);
  const [google, setGoogle] = useState(false);
  const oauthError = oauthErrorMessage(useSearchParams().get("error"));

  useEffect(() => {
    let cancelled = false;
    get<{ needs_setup: boolean; google_enabled: boolean }>("/auth/setup")
      .then((status) => {
        if (cancelled) return;
        setNeedsSetup(status.needs_setup);
        setGoogle(status.google_enabled);
      })
      .catch((err) => {
        if (cancelled) return;
        setNeedsSetup(false);
        if (err instanceof ApiError && (err.status === 0 || err.status >= 500)) onUnreachable();
      });
    return () => {
      cancelled = true;
    };
  }, [onUnreachable]);

  if (needsSetup === null) return <p className="py-8 text-center text-[13px] text-muted">Loading…</p>;
  return (
    <>
      {oauthError ? (
        <p role="alert" className="mb-4 rounded-md bg-bad-soft px-3 py-2 text-[13px] text-bad">
          {oauthError}
        </p>
      ) : null}
      {google ? (
        <>
          <GoogleButton label={needsSetup ? "Create the owner account with Google" : "Continue with Google"} />
          <OrDivider />
        </>
      ) : null}
      {needsSetup ? <CreateAdminForm /> : <SignInForm />}
    </>
  );
}

function UnreachableNotice() {
  return (
    <div className="mt-4 rounded-2xl border border-warn/40 bg-warn-soft p-4">
      <p className="flex items-start gap-2 text-[13px] text-warn">
        <WifiOff className="mt-0.5 size-4 shrink-0" />
        <span>
          <strong className="font-semibold">The Aentazo API isn&apos;t reachable.</strong> Start the API and worker (see
          docs/setup/local-dev.md), then reload this page to sign in.
        </span>
      </p>
    </div>
  );
}

export default function LoginPage() {
  const router = useRouter();
  const qc = useQueryClient();

  // If auth is already available (a real session or DISABLE_AUTH=true on the API), skip the
  // login screen and go straight to the dashboard.
  const [unreachable, setUnreachable] = useState(false);
  const markUnreachable = useCallback(() => setUnreachable(true), []);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const session = await api<{ authenticated: boolean }>("/auth/session", { redirectOn401: false });
        if (cancelled || !session.authenticated) return;
        const me = await api<Me>("/auth/me", { redirectOn401: false });
        if (cancelled) return;
        qc.setQueryData(["me"], me);
        router.replace("/");
      } catch (err) {
        if (!cancelled && err instanceof ApiError && (err.status === 0 || err.status >= 500)) setUnreachable(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [qc, router]);

  return (
    <div className="bg-grid flex min-h-screen items-center justify-center px-4 py-10">
      <div className="w-full max-w-[400px]">
        <div className="mb-7 flex flex-col items-center text-center">
          <BrandMark className="mb-4 size-10 text-ink drop-shadow-sm" />
          <h1 className="text-[22px] font-semibold tracking-tight text-ink">Sign in to Aentazo</h1>
          <p className="mt-1 text-[13.5px] text-ink-2">SEO and lead agent teams for every website you run.</p>
        </div>
        <div className="rounded-2xl border border-line bg-surface p-6 shadow-md">
          <Suspense fallback={null}>
            <AuthForm onUnreachable={markUnreachable} />
          </Suspense>
        </div>
        {unreachable ? <UnreachableNotice /> : null}
        <p className="mt-6 text-center text-[13px] text-muted">
          New company?{" "}
          <Link href="/register" className="font-medium text-accent hover:underline">
            Create a workspace
          </Link>
        </p>
      </div>
    </div>
  );
}
