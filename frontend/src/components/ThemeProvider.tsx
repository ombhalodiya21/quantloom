'use client'

import { usePathname } from 'next/navigation'
import { ThemeProvider as NextThemesProvider, useTheme as useNextTheme } from 'next-themes'

export type ThemeMode = 'dark' | 'light'
export type ThemePreference = ThemeMode | 'system'

function getRouteDefaultTheme(pathname: string | null): ThemeMode {
  if (!pathname) return 'light'
  if (
    pathname === '/' ||
    pathname.startsWith('/docs') ||
    pathname.startsWith('/pricing') ||
    pathname.startsWith('/compare') ||
    pathname.startsWith('/about') ||
    pathname.startsWith('/contact') ||
    pathname.startsWith('/blog') ||
    pathname.startsWith('/status') ||
    pathname.startsWith('/legal')
  ) {
    return 'light'
  }
  return 'dark'
}

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const pathname = usePathname()
  const routeDefault = getRouteDefaultTheme(pathname)
  return (
    <NextThemesProvider
      attribute="data-theme"
      defaultTheme={routeDefault}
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
