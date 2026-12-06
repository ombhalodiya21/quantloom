import type { ReactNode } from 'react'

export function SegmentedControl<T extends string>({ value, options, onChange, label }: {
  value: T
  options: { value: T; label: ReactNode; ariaLabel?: string }[]
  onChange: (value: T) => void
  label: string
}) {
  return (
    <div role="group" aria-label={label} className="inline-flex items-center rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-0.5">
      {options.map((option) => <button key={option.value} type="button" aria-label={option.ariaLabel} title={option.ariaLabel} aria-pressed={value === option.value} onClick={() => onChange(option.value)} className={`rounded-md px-2.5 py-1.5 text-xs transition ${value === option.value ? 'bg-[var(--bg-elevated)] text-[var(--text-primary)] shadow-sm' : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'}`}>{option.label}</button>)}
    </div>
  )
}
