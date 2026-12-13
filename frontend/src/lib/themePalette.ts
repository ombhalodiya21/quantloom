export type ResolvedThemeMode = 'dark' | 'light'

export interface ThemePalette {
  canvas: string
  surface: string
  elevated: string
  well: string
  border: string
  textPrimary: string
  textMuted: string
  brand: string
  emerald: string
  crimson: string
  blue: string
  amber: string
  cyan: string
  slate: string
  sky: string
  indigo: string
}

export const THEME_PALETTES: Record<ResolvedThemeMode, ThemePalette> = {
  dark: {
    canvas: '#111318',
    surface: '#181B22',
    elevated: '#222631',
    well: '#0D0F14',
    border: '#2A303D',
    textPrimary: '#E8ECF2',
    textMuted: '#8E98A8',
    brand: '#F98309',
    emerald: '#10B981',
    crimson: '#EF4444',
    blue: '#3B82F6',
    amber: '#F59E0B',
    cyan: '#22B8CF',
    slate: '#64748B',
    sky: '#38BDF8',
    indigo: '#818CF8',
  },
  light: {
    canvas: '#F6F7F9',
    surface: '#FFFFFF',
    elevated: '#EEF1F5',
    well: '#F8FAFC',
    border: '#D8DEE8',
    textPrimary: '#0F172A',
    textMuted: '#475569',
    brand: '#D96B00',
    emerald: '#059669',
    crimson: '#DC2626',
    blue: '#2563EB',
    amber: '#D97706',
    cyan: '#0E7490',
    slate: '#64748B',
    sky: '#0284C7',
    indigo: '#4F46E5',
  },
}

const CSS_VAR_MAP: Record<string, keyof ThemePalette> = {
  '--bg-canvas': 'canvas',
  '--bg-surface': 'surface',
  '--bg-elevated': 'elevated',
  '--bg-well': 'well',
  '--border-subtle': 'border',
  '--text-primary': 'textPrimary',
  '--text-muted': 'textMuted',
  '--accent-brand': 'brand',
  '--accent-emerald': 'emerald',
  '--accent-crimson': 'crimson',
  '--accent-blue': 'blue',
  '--accent-amber': 'amber',
  '--accent-cyan': 'cyan',
  '--accent-slate': 'slate',
  '--accent-sky': 'sky',
  '--accent-indigo': 'indigo',
  '--ql-bg': 'canvas',
  '--ql-surface': 'surface',
  '--ql-well': 'well',
  '--ql-border': 'border',
  '--ql-brand': 'brand',
  '--ql-primary': 'blue',
  '--ql-accent': 'cyan',
  '--ql-warning': 'amber',
  '--ql-danger': 'crimson',
  '--ql-success': 'emerald',
  '--ql-text': 'textPrimary',
  '--ql-muted': 'textMuted',
}

export function getThemeToken(
  theme: ResolvedThemeMode,
  token: string,
  fallback?: string,
): string {
  const palette = THEME_PALETTES[theme]
  const key = CSS_VAR_MAP[token]
  if (key) return palette[key]
  return fallback ?? palette.textPrimary
}

export function getThemeTokenAlpha(
  theme: ResolvedThemeMode,
  token: string,
  alpha: number,
): string {
  const hex = getThemeToken(theme, token).replace(/^#/, '')
  const normalized =
    hex.length === 3 ? [...hex].map((part) => part + part).join('') : hex
  if (!/^[0-9a-f]{6}$/i.test(normalized)) return `#${hex}`
  const r = parseInt(normalized.slice(0, 2), 16)
  const g = parseInt(normalized.slice(2, 4), 16)
  const b = parseInt(normalized.slice(4, 6), 16)
  return `rgba(${r}, ${g}, ${b}, ${alpha})`
}
