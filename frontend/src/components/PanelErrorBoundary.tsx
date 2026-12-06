'use client'

import React from 'react'
import { AlertTriangle, RotateCcw } from 'lucide-react'

interface PanelErrorBoundaryProps {
  panelName: string
  children: React.ReactNode
}

interface PanelErrorBoundaryState {
  hasError: boolean
  message: string
}

export class PanelErrorBoundary extends React.Component<
  PanelErrorBoundaryProps,
  PanelErrorBoundaryState
> {
  constructor(props: PanelErrorBoundaryProps) {
    super(props)
    this.state = { hasError: false, message: '' }
  }

  static getDerivedStateFromError(error: Error): PanelErrorBoundaryState {
    return {
      hasError: true,
      message: error?.message || 'Unexpected rendering error.',
    }
  }

  handleReset = () => {
    this.setState({ hasError: false, message: '' })
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="flex h-full min-h-[160px] flex-col items-center justify-center gap-2 bg-[var(--ql-surface)] p-4 text-center font-mono text-xs">
          <AlertTriangle className="h-5 w-5 text-[var(--accent-amber)]" />
          <div className="font-semibold text-[var(--ql-text)]">
            {this.props.panelName} encountered a rendering error
          </div>
          <p className="max-w-md text-[11px] text-[var(--ql-muted)]">{this.state.message}</p>
          <button
            type="button"
            onClick={this.handleReset}
            className="mt-1 inline-flex items-center gap-1.5 rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-3 py-1 text-[11px] font-medium text-[var(--ql-text)] hover:border-[var(--accent-blue)]"
          >
            <RotateCcw className="h-3 w-3" />
            <span>Reload Panel</span>
          </button>
        </div>
      )
    }

    return this.props.children
  }
}
