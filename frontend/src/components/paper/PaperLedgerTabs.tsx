'use client'

import { X } from 'lucide-react'
import {
  formatCurrency,
  formatPrice,
  formatQty,
  formatSignedDelta,
  formatTimestampTz,
} from '@/lib/formatters'
import type { LiveTick, PaperAccountSnapshot, PaperPosition } from '@/lib/types'

interface PaperPositionsTableProps {
  account: PaperAccountSnapshot | null
  ticks: Record<string, LiveTick>
  onClosePosition: (pos: PaperPosition) => void
}

export function PaperPositionsTable({
  account,
  ticks,
  onClosePosition,
}: PaperPositionsTableProps) {
  const positions = account?.positions ?? []
  const currency = account?.currency ?? 'USD'
  if (positions.length === 0) {
    return (
      <p className="text-[var(--ql-muted)]">
        No open positions in Paper Ledger ({currency}). Submit a MARKET/LIMIT/BRACKET order from the execution ticket.
      </p>
    )
  }

  return (
    <table className="ql-table-compact w-full text-left text-xs">
      <thead className="border-b border-[var(--ql-border)] text-[11px] text-[var(--ql-muted)]">
        <tr>
          <th>Symbol</th>
          <th>Side</th>
          <th className="text-right">Qty</th>
          <th className="text-right">Avg Entry</th>
          <th className="text-right">Live Mark</th>
          <th className="text-right">Unrealized PnL ({currency})</th>
          <th className="text-right">Action</th>
        </tr>
      </thead>
      <tbody className="divide-y divide-[var(--ql-border)]">
        {positions.map((pos) => {
          const mark = ticks[pos.symbol]?.price ?? pos.mark_price
          const liveUnrealized =
            pos.side === 'LONG'
              ? (mark - pos.avg_entry_price) * pos.qty
              : (pos.avg_entry_price - mark) * pos.qty
          const pnl = formatSignedDelta(liveUnrealized, 2, ` ${currency}`)
          return (
            <tr key={pos.symbol}>
              <td className="font-semibold text-[var(--text-primary)]">{pos.symbol}</td>
              <td>
                <span
                  className={`rounded border px-1.5 py-0.5 text-[10px] font-semibold ${
                    pos.side === 'LONG'
                      ? 'border-[color-mix(in_srgb,var(--accent-emerald)_40%,transparent)] text-[var(--accent-emerald)]'
                      : 'border-[color-mix(in_srgb,var(--accent-crimson)_40%,transparent)] text-[var(--accent-crimson)]'
                  }`}
                >
                  {pos.side}
                </span>
              </td>
              <td className="text-right tabular-nums">{formatQty(pos.qty, pos.symbol)}</td>
              <td className="text-right tabular-nums">{formatPrice(pos.avg_entry_price, pos.symbol)}</td>
              <td className="text-right tabular-nums">{formatPrice(mark, pos.symbol)}</td>
              <td
                className={`text-right font-semibold tabular-nums ${
                  pnl.tone === 'emerald'
                    ? 'text-[var(--accent-emerald)]'
                    : pnl.tone === 'crimson'
                      ? 'text-[var(--accent-crimson)]'
                      : 'text-[var(--text-muted)]'
                }`}
              >
                {pnl.text}
              </td>
              <td className="text-right">
                <button
                  type="button"
                  onClick={() => onClosePosition(pos)}
                  className="rounded border border-[color-mix(in_srgb,var(--accent-amber)_50%,transparent)] bg-[color-mix(in_srgb,var(--accent-amber)_10%,transparent)] px-2 py-0.5 text-[10px] font-semibold text-[var(--accent-amber)] hover:bg-[color-mix(in_srgb,var(--accent-amber)_20%,transparent)]"
                >
                  Flatten
                </button>
              </td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}

export function PaperOpenOrdersTable({
  account,
  onCancelOrder,
}: {
  account: PaperAccountSnapshot | null
  onCancelOrder: (orderId: string) => void
}) {
  const orders = account?.open_orders ?? []
  if (orders.length === 0) {
    return <p className="text-[var(--ql-muted)]">No working open orders.</p>
  }

  return (
    <table className="ql-table-compact w-full text-left text-xs">
      <thead className="border-b border-[var(--ql-border)] text-[11px] text-[var(--ql-muted)]">
        <tr>
          <th>Symbol</th>
          <th>Side</th>
          <th>Type</th>
          <th className="text-right">Qty</th>
          <th className="text-right">Trigger / Target</th>
          <th>Status</th>
          <th className="text-right">Cancel</th>
        </tr>
      </thead>
      <tbody className="divide-y divide-[var(--ql-border)]">
        {orders.map((ord) => {
          const targetDesc =
            ord.order_type === 'BRACKET'
              ? `TP ${ord.take_profit_price ?? '-'} / SL ${ord.stop_loss_price ?? '-'}`
              : ord.limit_price != null
                ? `LMT ${formatPrice(ord.limit_price, ord.symbol)}`
                : ord.stop_price != null
                  ? `SL ${formatPrice(ord.stop_price, ord.symbol)}`
                  : 'MKT'
          return (
            <tr key={ord.id}>
              <td className="font-semibold text-[var(--text-primary)]">{ord.symbol}</td>
              <td>
                <span
                  className={`font-semibold ${
                    ord.side === 'BUY' ? 'text-[var(--accent-emerald)]' : 'text-[var(--accent-crimson)]'
                  }`}
                >
                  {ord.side}
                </span>
              </td>
              <td>{ord.order_type}</td>
              <td className="text-right tabular-nums">{formatQty(ord.qty, ord.symbol)}</td>
              <td className="text-right tabular-nums">{targetDesc}</td>
              <td className="text-[var(--accent-blue)]">{ord.status}</td>
              <td className="text-right">
                <button
                  type="button"
                  onClick={() => onCancelOrder(ord.id)}
                  className="inline-flex items-center gap-0.5 rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2 py-0.5 text-[10px] text-[var(--ql-muted)] hover:border-[var(--accent-amber)] hover:text-[var(--accent-amber)]"
                >
                  <X className="h-3 w-3" />
                  <span>Cancel</span>
                </button>
              </td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}

export function PaperFillHistoryTable({ account }: { account: PaperAccountSnapshot | null }) {
  const fills = account?.fills ?? []
  const currency = account?.currency ?? 'USD'
  if (fills.length === 0) {
    return <p className="text-[var(--ql-muted)]">No filled paper executions recorded yet.</p>
  }

  return (
    <table className="ql-table-compact w-full text-left text-xs">
      <thead className="border-b border-[var(--ql-border)] text-[11px] text-[var(--ql-muted)]">
        <tr>
          <th>Time (UTC)</th>
          <th>Symbol</th>
          <th>Side</th>
          <th>Type</th>
          <th className="text-right">Qty</th>
          <th className="text-right">Fill Price</th>
          <th className="text-right">Fee / Slip ({currency})</th>
          <th className="text-right">Realized PnL ({currency})</th>
        </tr>
      </thead>
      <tbody className="divide-y divide-[var(--ql-border)]">
        {fills.map((fill, idx) => {
          const pnl = formatSignedDelta(fill.realized_pnl, 2, ` ${currency}`)
          return (
            <tr key={fill.id} className={idx === 0 ? 'ql-fill-highlight' : undefined}>
              <td className="text-[var(--ql-muted)]">
                {formatTimestampTz(fill.executed_at, 'UTC')}
              </td>
              <td className="font-semibold text-[var(--text-primary)]">{fill.symbol}</td>
              <td>
                <span
                  className={`font-semibold ${
                    fill.side === 'BUY' ? 'text-[var(--accent-emerald)]' : 'text-[var(--accent-crimson)]'
                  }`}
                >
                  {fill.side}
                </span>
              </td>
              <td>{fill.order_type}</td>
              <td className="text-right tabular-nums">{formatQty(fill.qty, fill.symbol)}</td>
              <td className="text-right tabular-nums">{formatPrice(fill.fill_price, fill.symbol)}</td>
              <td className="text-right tabular-nums text-[var(--ql-muted)]">
                {formatCurrency(fill.commission, currency)} / {formatCurrency(fill.slippage_cost, currency)}
              </td>
              <td
                className={`text-right font-semibold tabular-nums ${
                  pnl.tone === 'emerald'
                    ? 'text-[var(--accent-emerald)]'
                    : pnl.tone === 'crimson'
                      ? 'text-[var(--accent-crimson)]'
                      : 'text-[var(--text-muted)]'
                }`}
              >
                {pnl.text}
              </td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}
