"use client";

import { useSearchParams } from "next/navigation";

const ERRORS: Record<string, string> = {
  google_disabled: "Google sign-in isn't configured on this server.",
  google_cancelled: "Google sign-in was cancelled.",
  google_state: "That sign-in link expired. Please try again.",
  google_exchange: "Google rejected the sign-in. Please try again.",
  google_unreachable: "Couldn't reach Google. Please try again.",
  google_unverified: "Your Google email isn't verified, so it can't be used to sign in.",
  no_account: "No LayerFlow account exists for that Google email. Ask your administrator for an invite.",
  account_disabled: "This account has been disabled.",
  rate_limited: "Too many attempts. Wait a few minutes and try again.",
  no_tenant: "The server isn't initialised yet. Contact your administrator.",
};

export function oauthErrorMessage(code: string | null): string | null {
  return code ? (ERRORS[code] ?? "Sign-in failed. Please try again.") : null;
}

export function GoogleButton({ label = "Continue with Google" }: { label?: string }) {
  const params = useSearchParams();
  const next = params.get("next");
  const href = `/api/v1/auth/google/start${next && next.startsWith("/") && !next.startsWith("//") ? `?next=${encodeURIComponent(next)}` : ""}`;
  return (
    <a
      href={href}
      className="flex h-10 w-full items-center justify-center gap-2.5 rounded-lg border border-line bg-surface text-[13.5px] font-medium text-ink shadow-sm transition-colors hover:bg-bg focus-visible:outline-2 focus-visible:outline-accent"
    >
      <svg viewBox="0 0 48 48" className="size-[18px]" aria-hidden>
        <path fill="#EA4335" d="M24 9.5c3.5 0 6.6 1.2 9.1 3.6l6.8-6.8C35.8 2.4 30.3 0 24 0 14.6 0 6.5 5.4 2.6 13.2l7.9 6.1C12.4 13.6 17.7 9.5 24 9.5z" />
        <path fill="#4285F4" d="M46.5 24.5c0-1.6-.1-3.1-.4-4.5H24v9h12.7c-.6 3-2.2 5.4-4.7 7.1l7.6 5.9c4.4-4.1 6.9-10.1 6.9-17.5z" />
        <path fill="#FBBC05" d="M10.5 28.7c-.5-1.4-.8-3-.8-4.7s.3-3.2.8-4.7l-7.9-6.1C.9 16.4 0 20.1 0 24s.9 7.6 2.6 10.8l7.9-6.1z" />
        <path fill="#34A853" d="M24 48c6.5 0 11.9-2.1 15.9-5.8l-7.6-5.9c-2.1 1.4-4.9 2.3-8.3 2.3-6.3 0-11.6-4.1-13.5-9.8l-7.9 6.1C6.5 42.6 14.6 48 24 48z" />
      </svg>
      {label}
    </a>
  );
}

export function OrDivider() {
  return (
    <div className="my-4 flex items-center gap-3 text-[12px] text-muted" aria-hidden>
      <span className="h-px flex-1 bg-line" />
      or
      <span className="h-px flex-1 bg-line" />
    </div>
  );
}
