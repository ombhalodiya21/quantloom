'use client'

import { ThemeProvider as NextThemesProvider, useTheme as useNextTheme } from 'next-themes'

export type ThemeMode = 'dark' | 'light'
export type ThemePreference = ThemeMode | 'system'

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  return (
    <NextThemesProvider
      attribute="data-theme"
      defaultTheme="system"
      enableSystem
      storageKey="quantloom_theme"
      disableTransitionOnChange
    >
      {children}
    </NextThemesProvider>
  )
}

export function useTheme() {
  const { theme, resolvedTheme, setTheme } = useNextTheme()
  const activeTheme: ThemeMode = resolvedTheme === 'light' ? 'light' : 'dark'
  return {
    theme: activeTheme,
    preference: (theme === 'light' || theme === 'dark' ? theme : 'system') as ThemePreference,
    setTheme,
    toggleTheme: () => setTheme(activeTheme === 'dark' ? 'light' : 'dark'),
  }
}
