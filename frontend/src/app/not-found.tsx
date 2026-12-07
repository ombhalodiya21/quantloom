import Link from 'next/link'

export default function NotFound() {
  return (
    <main className="mx-auto flex min-h-[70vh] max-w-lg flex-col items-center justify-center px-6 text-center">
      <p className="font-mono text-xs uppercase tracking-[0.22em] text-[var(--accent-amber)]">
        404 · Not Found
      </p>
      <h1 className="mt-2 font-display text-3xl font-semibold">Page not found</h1>
      <p className="mt-2 text-sm text-[var(--text-muted)]">
        The requested workspace, strategy, or documentation route does not exist.
      </p>
      <div className="mt-6 flex gap-3">
        <Link
          href="/"
          className="rounded-md bg-[var(--accent-blue)] px-4 py-2 text-xs font-semibold text-white"
        >
          Back to Home
        </Link>
        <Link
          href="/docs"
          className="rounded-md border border-[var(--border-subtle)] px-4 py-2 text-xs font-medium"
        >
          Browse Docs
        </Link>
      </div>
    </main>
  )
}
