/** @type {import('tailwindcss').Config} */
const config = {
  theme: {
    extend: {
      colors: {
        canvas: 'var(--bg-canvas)',
        surface: 'var(--bg-surface)',
        elevated: 'var(--bg-elevated)',
        well: 'var(--bg-well)',
        line: 'var(--border-subtle)',
        ink: 'var(--text-primary)',
        muted: 'var(--text-muted)',
        brand: 'var(--accent-brand)',
        emerald: 'var(--accent-emerald)',
        crimson: 'var(--accent-crimson)',
        blue: 'var(--accent-blue)',
        amber: 'var(--accent-amber)',
      },
      zIndex: {
        60: '60',
      },
    },
  },
}

export default config
