import React from 'react'

export interface QuantLoomLogoProps {
  variant?: 'icon' | 'lockup'
  size?: number
  className?: string
}

/**
 * Geometric woven-loom "Q" emblem matching QuantLoom brand identity:
 * interlocking royal blue (var(--accent-blue)) & cyan (var(--accent-cyan)) weave inside concentric rings
 * with an amber (var(--accent-amber)) signal junction at the Q tail.
 */
export function QuantLoomLogo({
  variant = 'lockup',
  size = 32,
  className = '',
}: QuantLoomLogoProps) {
  const icon = (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
      className="shrink-0"
    >
      <path
        d="M36 42L45 33L56 44L47 53L36 42Z"
        fill="var(--bg-canvas)"
        stroke="var(--ql-border)"
        strokeWidth="2"
        strokeLinejoin="miter"
      />
      <circle
        cx="30"
        cy="30"
        r="24"
        fill="var(--bg-canvas)"
        stroke="var(--ql-text)"
        strokeOpacity="0.82"
        strokeWidth="2"
      />
      <circle cx="30" cy="30" r="19.5" stroke="var(--border-subtle)" strokeWidth="1.25" strokeDasharray="9 4.5" />
      <circle cx="30" cy="30" r="14.5" stroke="var(--text-muted)" strokeWidth="1.1" strokeDasharray="6 4" />
      <path d="M40 38L44 42" stroke="var(--bg-canvas)" strokeWidth="6" />
      <path d="M30 6.5V12.5M30 47.5V53.5M6.5 30H12.5M47.5 30H53.5" stroke="var(--accent-blue)" strokeWidth="3.5" />
      <path
        d="M16 18C22 10 38 10 44 18C49 25 49 34 44 40"
        stroke="var(--accent-blue)"
        strokeWidth="3.8"
        strokeLinecap="round"
      />
      <path d="M16 42C22 50 35 49 41 44L52 51" stroke="var(--accent-blue)" strokeWidth="4" />
      <path d="M15 39L39 15" stroke="var(--bg-canvas)" strokeWidth="6.4" />
      <path d="M15 39L39 15" stroke="var(--accent-blue)" strokeWidth="4" />
      <path d="M13 33L33 13" stroke="var(--bg-canvas)" strokeWidth="6" />
      <path d="M13 33L33 13" stroke="var(--accent-cyan)" strokeWidth="3.8" />
      <path d="M21 47L46 22" stroke="var(--bg-canvas)" strokeWidth="6" />
      <path d="M21 47L46 22" stroke="var(--accent-cyan)" strokeWidth="3.8" />
      <path d="M17 17L42 42" stroke="var(--bg-canvas)" strokeWidth="6.4" />
      <path d="M17 17L49 49" stroke="var(--accent-cyan)" strokeWidth="3.8" />
      <path d="M24 12L42 30" stroke="var(--bg-canvas)" strokeWidth="6" />
      <path d="M24 12L42 30" stroke="var(--accent-blue)" strokeWidth="3.8" />
      <path d="M12 24L30 42" stroke="var(--bg-canvas)" strokeWidth="6" />
      <path d="M12 24L30 42" stroke="var(--accent-blue)" strokeWidth="3.8" />
      <rect
        x="27.2"
        y="27.2"
        width="5.6"
        height="5.6"
        transform="rotate(45 30 30)"
        fill="var(--accent-blue)"
        stroke="var(--bg-canvas)"
        strokeWidth="1.1"
      />
      <circle cx="24" cy="24" r="0.9" fill="var(--text-primary)" />
      <circle cx="36" cy="24" r="0.9" fill="var(--text-primary)" />
      <circle cx="24" cy="36" r="0.9" fill="var(--text-primary)" />
      <rect
        x="38.2"
        y="40.5"
        width="4.4"
        height="4.4"
        transform="rotate(45 40.4 42.7)"
        fill="var(--accent-amber)"
        stroke="var(--bg-canvas)"
        strokeWidth="0.9"
      />
    </svg>
  )

  if (variant === 'icon') {
    return <span className={`inline-flex items-center ${className}`}>{icon}</span>
  }

  return (
    <span className={`inline-flex items-center gap-2.5 select-none ${className}`}>
      {icon}
      <span className="font-display text-[17px] font-bold tracking-[-0.02em] text-[var(--ql-text)]">
        QuantLoom
      </span>
    </span>
  )
}
