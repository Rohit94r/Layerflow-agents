import { NextResponse, type NextRequest } from "next/server";

// "/" is the Anetazo AI landing page for visitors without a session, and the dashboard for signed-in users.
// The landing page is the original static HTML in public/landing (copied by scripts/sync-landing.mjs), with
// separate desktop and mobile builds picked by user agent, the same rule the page's own vercel.json used.
// Signing out deletes the session cookie, so "/" shows the landing page again.

const SESSION_COOKIE = "lf_session"; // aentazo/core/security.py
const MOBILE = /Mobi|Android|iPhone|iPod/i;

export function proxy(request: NextRequest) {
  const signedIn = Boolean(request.cookies.get(SESSION_COOKIE)?.value);
  let res: NextResponse;
  if (signedIn) {
    res = NextResponse.next();
  } else {
    const page = MOBILE.test(request.headers.get("user-agent") ?? "") ? "mobile" : "desktop";
    res = NextResponse.rewrite(new URL(`/landing/${page}.html`, request.url));
    res.headers.set("Cache-Control", "private, no-cache");
  }
  // The same URL answers differently per session and device: keep shared caches from mixing them up.
  res.headers.set("Vary", "Cookie, User-Agent");
  return res;
}

export const config = {
  matcher: ["/"],
};
