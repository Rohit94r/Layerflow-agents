import { NextResponse, type NextRequest } from "next/server";

// The Anetazo website lives in public/ as plain static files, cloned unchanged from anetazo-website:
//   public/landing/index.html  -> "/"                for visitors without a session (signed-in users get the dashboard)
//   public/landing/ai.html     -> "/agents/improved" for everyone (the Anetazo AI page)
//   public/assets/             -> the pages' CSS, JS, fonts and media (both pages load them from /assets/)
// Signing out deletes the session cookie, so "/" shows the website again.

const SESSION_COOKIE = "lf_session"; // aentazo/core/security.py

export function proxy(request: NextRequest) {
  const { pathname } = request.nextUrl;
  if (pathname.startsWith("/agents/improved")) {
    return NextResponse.rewrite(new URL("/landing/ai.html", request.url));
  }
  const signedIn = Boolean(request.cookies.get(SESSION_COOKIE)?.value);
  let res: NextResponse;
  if (signedIn) {
    res = NextResponse.next();
  } else {
    res = NextResponse.rewrite(new URL("/landing/index.html", request.url));
    res.headers.set("Cache-Control", "private, no-cache");
  }
  // The same URL answers differently per session: keep shared caches from mixing them up.
  res.headers.set("Vary", "Cookie");
  return res;
}

export const config = {
  matcher: ["/", "/agents/improved"],
};
