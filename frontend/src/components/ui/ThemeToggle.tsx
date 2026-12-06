'use client'

import { Laptop, Moon, Sun } from 'lucide-react'
import { useTheme, type ThemePreference } from '../ThemeProvider'
import { SegmentedControl } from './SegmentedControl'

export function ThemeToggle({ compact = false }: { compact?: boolean }) {
  const { preference, setTheme } = useTheme()
  const options = [
    { value: 'light' as const, ariaLabel: 'Switch to light mode', label: <><Sun className="h-3.5 w-3.5" />{!compact && 'Light'}</> },
    { value: 'dark' as const, ariaLabel: 'Switch to dark mode', label: <><Moon className="h-3.5 w-3.5" />{!compact && 'Dark'}</> },
    { value: 'system' as const, ariaLabel: 'Use system theme', label: <><Laptop className="h-3.5 w-3.5" />{!compact && 'System'}</> },
  ]
  return <SegmentedControl<ThemePreference> value={preference} options={options} onChange={setTheme} label="Color theme" />
}
