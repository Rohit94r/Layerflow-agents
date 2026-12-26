import { NextResponse, type NextRequest } from "next/server";

// "/" is the Anetazo AI landing page for visitors without a session, and the dashboard for signed-in users.
// The landing page is the static Anetazo AI page in public/landing (copied from the anetazo repo by
// scripts/sync-landing.mjs). It is one responsive page for every device.
// Signing out deletes the session cookie, so "/" shows the landing page again.

const SESSION_COOKIE = "lf_session"; // aentazo/core/security.py

export function proxy(request: NextRequest) {
  const signedIn = Boolean(request.cookies.get(SESSION_COOKIE)?.value);
  let res: NextResponse;
  if (signedIn) {
    res = NextResponse.next();
  } else {
    res = NextResponse.rewrite(new URL("/landing/index.html", request.url));
    res.headers.set("Cache-Control", "private, no-cache");
  }
  // The same URL answers differently with and without a session: keep shared caches from mixing them up.
  res.headers.set("Vary", "Cookie");
  return res;
}

export const config = {
  matcher: ["/"],
};
