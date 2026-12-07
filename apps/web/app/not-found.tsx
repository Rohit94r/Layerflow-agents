import Link from "next/link";

export default function NotFound() {
  return (
    <main className="bg-grid flex min-h-screen items-center justify-center px-4 py-10">
      <div className="w-full max-w-[440px] rounded-2xl border border-line bg-surface p-6 text-center shadow-md">
        <p className="text-[11px] font-semibold tracking-[0.18em] text-accent uppercase">404</p>
        <h1 className="mt-2 text-[20px] font-semibold tracking-tight text-ink">This page isn&apos;t here</h1>
        <p className="mx-auto mt-2 max-w-[340px] text-[13.5px] text-muted">
          The link may be old, or the app was deployed without the dashboard folder. Open the home page to see the sample data.
        </p>
        <Link
          href="/"
          className="mt-5 inline-flex h-10 items-center justify-center rounded-lg bg-accent-solid px-4 text-sm font-medium text-accent-ink shadow-sm hover:bg-accent-2"
        >
          Go to dashboard
        </Link>
        <p className="mt-4 text-[11.5px] text-muted">
          Vercel: set <strong className="font-medium text-ink-2">Root Directory</strong> to <code>apps/web</code>, then redeploy.
        </p>
      </div>
    </main>
  );
}
