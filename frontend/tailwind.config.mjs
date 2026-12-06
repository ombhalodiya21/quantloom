/** @type {import('tailwindcss').Config} */
const config = {
  theme: {
    extend: {
      colors: {
        canvas: 'var(--bg-canvas)',
        surface: 'var(--bg-surface)',
        elevated: 'var(--bg-elevated)',
        line: 'var(--border-subtle)',
        ink: 'var(--text-primary)',
        muted: 'var(--text-muted)',
        emerald: 'var(--accent-emerald)',
        crimson: 'var(--accent-crimson)',
        blue: 'var(--accent-blue)',
        amber: 'var(--accent-amber)',
      },
    },
  },
}

export default config
