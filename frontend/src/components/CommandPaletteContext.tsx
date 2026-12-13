'use client'

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import { useRouter } from 'next/navigation'
import {
  fetchBacktestHistory,
  fetchLiveDeployments,
  fetchProjects,
} from '@/lib/api'
import type {
  BacktestRunSummary,
  EnvironmentMode,
  LiveDeploymentSummary,
  ManagedProject,
} from '@/lib/types'
import { CommandPalette } from './CommandPalette'

export interface WorkspaceCommandHandlers {
  onSelectSymbol?: (symbol: string) => void
  onSwitchEnvironment?: (env: EnvironmentMode) => void
  onRunBacktest?: () => void
  onOpenAiStrategist?: () => void
  onToggleKillSwitch?: () => void
  killSwitchEngaged?: boolean
}

interface CommandPaletteContextValue {
  open: boolean
  openPalette: () => void
  closePalette: () => void
  togglePalette: () => void
  registerWorkspaceHandlers: (handlers: WorkspaceCommandHandlers | null) => void
}

const CommandPaletteContext = createContext<CommandPaletteContextValue | null>(null)

export function useCommandPalette() {
  const ctx = useContext(CommandPaletteContext)
  if (!ctx) {
    throw new Error('useCommandPalette must be used within CommandPaletteProvider')
  }
  return ctx
}

export function useCommandPaletteOptional(): CommandPaletteContextValue | null {
  return useContext(CommandPaletteContext)
}

export function CommandPaletteProvider({ children }: { children: ReactNode }) {
  const router = useRouter()
  const [open, setOpen] = useState(false)
  const [handlers, setHandlers] = useState<WorkspaceCommandHandlers | null>(null)
  const [projects, setProjects] = useState<ManagedProject[]>([])
  const [backtests, setBacktests] = useState<BacktestRunSummary[]>([])
  const [deployments, setDeployments] = useState<LiveDeploymentSummary[]>([])

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setOpen((prev) => !prev)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [])

  useEffect(() => {
    if (!open) return
    let active = true
    void Promise.all([
      fetchProjects({ sort: 'updated' }).catch(() => [] as ManagedProject[]),
      fetchBacktestHistory({ limit: 12 }).catch(() => [] as BacktestRunSummary[]),
      fetchLiveDeployments().catch(() => [] as LiveDeploymentSummary[]),
    ]).then(([projList, btList, depList]) => {
      if (!active) return
      setProjects(projList.slice(0, 12))
      setBacktests(btList.slice(0, 12))
      setDeployments(depList.slice(0, 12))
    })
    return () => {
      active = false
    }
  }, [open])

  const openPalette = useCallback(() => setOpen(true), [])
  const closePalette = useCallback(() => setOpen(false), [])
  const togglePalette = useCallback(() => setOpen((prev) => !prev), [])
  const registerWorkspaceHandlers = useCallback((next: WorkspaceCommandHandlers | null) => {
    setHandlers(next)
  }, [])

  const selectSymbol = useCallback(
    (symbol: string) => {
      if (handlers?.onSelectSymbol) {
        handlers.onSelectSymbol(symbol)
        return
      }
      router.push(`/lab?symbol=${encodeURIComponent(symbol)}`)
    },
    [handlers, router],
  )

  const switchEnvironment = useCallback(
    (env: EnvironmentMode) => {
      if (handlers?.onSwitchEnvironment) {
        handlers.onSwitchEnvironment(env)
        return
      }
      router.push(`/lab?env=${encodeURIComponent(env)}`)
    },
    [handlers, router],
  )

  const runBacktest = useCallback(() => {
    if (handlers?.onRunBacktest) {
      handlers.onRunBacktest()
      return
    }
    router.push('/lab')
  }, [handlers, router])

  const openAiStrategist = useCallback(() => {
    if (handlers?.onOpenAiStrategist) {
      handlers.onOpenAiStrategist()
      return
    }
    router.push('/lab?panel=ai')
  }, [handlers, router])

  const toggleKillSwitch = useCallback(() => {
    if (handlers?.onToggleKillSwitch) {
      handlers.onToggleKillSwitch()
      return
    }
    router.push('/live')
  }, [handlers, router])

  const value = useMemo(
    () => ({
      open,
      openPalette,
      closePalette,
      togglePalette,
      registerWorkspaceHandlers,
    }),
    [open, openPalette, closePalette, togglePalette, registerWorkspaceHandlers],
  )

  return (
    <CommandPaletteContext.Provider value={value}>
      {children}
      <CommandPalette
        open={open}
        onClose={closePalette}
        onSelectSymbol={selectSymbol}
        onSwitchEnvironment={switchEnvironment}
        onRunBacktest={runBacktest}
        onOpenAiStrategist={openAiStrategist}
        onToggleKillSwitch={toggleKillSwitch}
        killSwitchEngaged={Boolean(handlers?.killSwitchEngaged)}
        projects={projects}
        backtests={backtests}
        deployments={deployments}
      />
    </CommandPaletteContext.Provider>
  )
}
