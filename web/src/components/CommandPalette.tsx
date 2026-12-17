/**
 * Ctrl+K command palette.
 *
 * Queries `/api/market/instruments?q=...` and narrows the response client-side
 * as well, so partial venue/symbol/name matches always appear. Full keyboard
 * control: Up/Down move the active option, Enter selects, Escape closes.
 */

import { Search } from "lucide-react";
import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";

import { fetchInstruments } from "../services/apiClient";
import { SCOPES } from "./TopBar";
import type { Instrument } from "../types/workspace";

function scopeLabel(assetClass: string): string {
  const match = SCOPES.find((scope) => scope.id === assetClass);
  return match?.label ?? assetClass;
}

function matchesQuery(instrument: Instrument, query: string): boolean {
  if (!query) return true;
  const needle = query.trim().toLowerCase();
  if (!needle) return true;
  return (
    instrument.canonical_id.toLowerCase().includes(needle) ||
    instrument.symbol.toLowerCase().includes(needle) ||
    instrument.name.toLowerCase().includes(needle) ||
    instrument.venue.toLowerCase().includes(needle)
  );
}

export interface CommandPaletteProps {
  open: boolean;
  onClose: () => void;
  onSelect: (instrument: Instrument) => void;
}

export function CommandPalette({ open, onClose, onSelect }: CommandPaletteProps) {
  const [query, setQuery] = useState("");
  const [instruments, setInstruments] = useState<Instrument[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const requestId = useRef(0);
  const listboxId = useId();

  const results = useMemo(
    () => instruments.filter((instrument) => matchesQuery(instrument, query)),
    [instruments, query],
  );

  useEffect(() => {
    if (!open) return;
    setQuery("");
    setActiveIndex(0);
    setError(null);
    inputRef.current?.focus();
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const current = ++requestId.current;
    setLoading(true);

    fetchInstruments(undefined, query.trim() || undefined)
      .then((envelope) => {
        if (requestId.current !== current) return;
        setInstruments(envelope.data);
        setActiveIndex(0);
        setError(null);
      })
      .catch((cause: unknown) => {
        if (requestId.current !== current) return;
        setInstruments([]);
        setError(cause instanceof Error ? cause.message : "Instrument search failed.");
      })
      .finally(() => {
        if (requestId.current === current) setLoading(false);
      });
  }, [open, query]);

  const commit = useCallback(
    (instrument: Instrument) => {
      onSelect(instrument);
      onClose();
    },
    [onSelect, onClose],
  );

  if (!open) return null;

  const activeInstrument = results[activeIndex];

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center px-4 pt-24">
      <div
        className="absolute inset-0 bg-black/40"
        onClick={onClose}
        aria-hidden="true"
      />
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Search instruments"
        className="relative w-full max-w-xl overflow-hidden rounded-2xl border border-[var(--ql-border-strong)] bg-[var(--ql-surface-elevated)] shadow-2xl"
        onKeyDown={(event) => {
          if (event.key === "Escape") {
            event.preventDefault();
            onClose();
            return;
          }
          if (event.key === "ArrowDown") {
            event.preventDefault();
            setActiveIndex((index) => Math.min(index + 1, Math.max(results.length - 1, 0)));
            return;
          }
          if (event.key === "ArrowUp") {
            event.preventDefault();
            setActiveIndex((index) => Math.max(index - 1, 0));
            return;
          }
          if (event.key === "Enter" && activeInstrument) {
            event.preventDefault();
            commit(activeInstrument);
          }
        }}
      >
        <div className="flex items-center gap-2 border-b border-[var(--ql-border)] px-3 py-2.5">
          <Search size={16} aria-hidden="true" className="text-[var(--ql-subtle)]" />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search symbols, venues, or names…"
            aria-label="Search symbols"
            aria-controls={listboxId}
            aria-activedescendant={
              activeInstrument ? `${listboxId}-option-${activeInstrument.canonical_id}` : undefined
            }
            autoFocus
            autoComplete="off"
            spellCheck={false}
            className="w-full bg-transparent text-sm text-[var(--ql-fg)] outline-none placeholder:text-[var(--ql-subtle)]"
          />
          <kbd className="rounded border border-[var(--ql-border)] px-1.5 py-0.5 text-[10px] font-semibold text-[var(--ql-subtle)]">
            Esc
          </kbd>
        </div>

        <ul
          id={listboxId}
          role="listbox"
          aria-label="Instrument results"
          className="max-h-80 overflow-y-auto py-1"
        >
          {loading && results.length === 0 ? (
            <li className="px-4 py-3 text-xs text-[var(--ql-muted)]">Searching instruments…</li>
          ) : null}
          {!loading && error ? (
            <li className="px-4 py-3 text-xs text-[var(--ql-danger)]">{error}</li>
          ) : null}
          {!loading && !error && results.length === 0 ? (
            <li className="px-4 py-3 text-xs text-[var(--ql-muted)]">
              No instruments match “{query}”.
            </li>
          ) : null}
          {results.map((instrument, index) => {
            const active = index === activeIndex;
            return (
              <li
                key={instrument.canonical_id}
                id={`${listboxId}-option-${instrument.canonical_id}`}
                role="option"
                aria-selected={active}
                tabIndex={-1}
                onClick={() => commit(instrument)}
                onMouseEnter={() => setActiveIndex(index)}
                className={`mx-1 flex cursor-pointer items-center justify-between gap-3 rounded-lg px-3 py-2 text-sm ${
                  active
                    ? "bg-[var(--ql-accent-soft)] text-[var(--ql-fg)]"
                    : "text-[var(--ql-muted)] hover:bg-[var(--ql-surface-muted)]"
                }`}
              >
                <span className="flex min-w-0 flex-col">
                  <span className="truncate font-medium">{instrument.symbol}</span>
                  <span className="truncate text-[11px] text-[var(--ql-subtle)]">
                    {instrument.name}
                  </span>
                </span>
                <span className="flex shrink-0 items-center gap-2 text-[11px]">
                  <span className="rounded-full border border-[var(--ql-border)] px-2 py-0.5 font-medium text-[var(--ql-subtle)]">
                    {scopeLabel(instrument.asset_class)}
                  </span>
                  <span className="tabular-nums text-[var(--ql-subtle)]">
                    {instrument.canonical_id}
                  </span>
                </span>
              </li>
            );
          })}
        </ul>

        <div className="flex items-center justify-between border-t border-[var(--ql-border)] px-3 py-2 text-[11px] text-[var(--ql-subtle)]">
          <span>↑ ↓ navigate · Enter select · Esc close</span>
          <span>{results.length} instrument{results.length === 1 ? "" : "s"}</span>
        </div>
      </div>
    </div>
  );
}
