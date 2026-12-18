/**
 * Command Center right-hand Intelligence Dock.
 *
 * Hosts contextual rail widgets beside the primary workspace (watchlist,
 * sessions, and future catalyst cards) inside one consistent frame. Phase 8
 * uses it to dock the watchlist next to the F&O Command Center.
 */

import type { ReactNode } from "react";

export interface IntelligenceDockProps {
  title?: string;
  subtitle?: string;
  children: ReactNode;
}

export function IntelligenceDock({
  title = "Intelligence Dock",
  subtitle = "Sessions, watchlist, and workspace context.",
  children,
}: IntelligenceDockProps) {
  return (
    <aside
      aria-label={title}
      data-testid="intelligence-dock"
      className="flex min-h-0 min-w-0 flex-col gap-2"
    >
      <div className="rounded-2xl border border-[var(--ql-border)] bg-[var(--ql-surface)] px-3 py-2.5">
        <p className="text-[10px] font-semibold uppercase tracking-[0.16em] text-[var(--ql-accent)]">
          {title}
        </p>
        <p className="mt-0.5 text-[11px] leading-4 text-[var(--ql-muted)]">{subtitle}</p>
      </div>
      {children}
    </aside>
  );
}
