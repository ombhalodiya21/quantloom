'use client'

import { X } from 'lucide-react'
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
  if (positions.length === 0) {
    return (
      <p className="text-[var(--ql-muted)]">
        No open positions in Paper Ledger. Submit a MARKET/LIMIT/BRACKET order from the Quick-Trade ticket.
      </p>
    )
  }

  return (
    <table className="w-full text-left text-xs">
      <thead className="border-b border-[var(--ql-border)] text-[11px] text-[var(--ql-muted)]">
        <tr>
          <th className="py-1.5">Symbol</th>
          <th className="py-1.5">Side</th>
          <th className="py-1.5 text-right">Qty</th>
          <th className="py-1.5 text-right">Avg Entry</th>
          <th className="py-1.5 text-right">Live Mark</th>
          <th className="py-1.5 text-right">Unrealized PnL</th>
          <th className="py-1.5 text-right">Action</th>
        </tr>
      </thead>
      <tbody className="divide-y divide-[var(--ql-border)]">
        {positions.map((pos) => {
          const mark = ticks[pos.symbol]?.price ?? pos.mark_price
          const liveUnrealized =
            pos.side === 'LONG'
              ? (mark - pos.avg_entry_price) * pos.qty
              : (pos.avg_entry_price - mark) * pos.qty
          return (
            <tr key={pos.symbol}>
              <td className="py-1.5 font-semibold">{pos.symbol}</td>
              <td
                className={`py-1.5 font-semibold ${
                  pos.side === 'LONG' ? 'text-[var(--accent-cyan)]' : 'text-[var(--accent-amber)]'
                }`}
              >
                {pos.side}
              </td>
              <td className="py-1.5 text-right">{pos.qty.toFixed(4)}</td>
              <td className="py-1.5 text-right">{pos.avg_entry_price.toFixed(2)}</td>
              <td className="py-1.5 text-right">{mark.toFixed(2)}</td>
              <td
                className={`py-1.5 text-right font-semibold ${
                  liveUnrealized >= 0 ? 'text-[var(--accent-cyan)]' : 'text-[var(--accent-amber)]'
                }`}
              >
                {liveUnrealized >= 0 ? '+' : ''}
                {liveUnrealized.toFixed(2)}
              </td>
              <td className="py-1.5 text-right">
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
    <table className="w-full text-left text-xs">
      <thead className="border-b border-[var(--ql-border)] text-[11px] text-[var(--ql-muted)]">
        <tr>
          <th className="py-1.5">Symbol</th>
          <th className="py-1.5">Side</th>
          <th className="py-1.5">Type</th>
          <th className="py-1.5 text-right">Qty</th>
          <th className="py-1.5 text-right">Trigger / Target</th>
          <th className="py-1.5">Status</th>
          <th className="py-1.5 text-right">Cancel</th>
        </tr>
      </thead>
      <tbody className="divide-y divide-[var(--ql-border)]">
        {orders.map((ord) => {
          const targetDesc =
            ord.order_type === 'BRACKET'
              ? `TP ${ord.take_profit_price ?? '-'} / SL ${ord.stop_loss_price ?? '-'}`
              : ord.limit_price != null
                ? `LMT ${ord.limit_price.toFixed(2)}`
                : ord.stop_price != null
                  ? `SL ${ord.stop_price.toFixed(2)}`
                  : 'MKT'
          return (
            <tr key={ord.id}>
              <td className="py-1.5 font-semibold">{ord.symbol}</td>
              <td
                className={`py-1.5 font-semibold ${
                  ord.side === 'BUY' ? 'text-[var(--accent-cyan)]' : 'text-[var(--accent-amber)]'
                }`}
              >
                {ord.side}
              </td>
              <td className="py-1.5">{ord.order_type}</td>
              <td className="py-1.5 text-right">{ord.qty.toFixed(4)}</td>
              <td className="py-1.5 text-right">{targetDesc}</td>
              <td className="py-1.5 text-[var(--accent-cyan)]">{ord.status}</td>
              <td className="py-1.5 text-right">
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
  if (fills.length === 0) {
    return <p className="text-[var(--ql-muted)]">No filled paper executions recorded yet.</p>
  }

  return (
    <table className="w-full text-left text-xs">
      <thead className="border-b border-[var(--ql-border)] text-[11px] text-[var(--ql-muted)]">
        <tr>
          <th className="py-1.5">Time (UTC)</th>
          <th className="py-1.5">Symbol</th>
          <th className="py-1.5">Side</th>
          <th className="py-1.5">Type</th>
          <th className="py-1.5 text-right">Qty</th>
          <th className="py-1.5 text-right">Fill Price</th>
          <th className="py-1.5 text-right">Fee / Slip</th>
          <th className="py-1.5 text-right">Realized PnL</th>
        </tr>
      </thead>
      <tbody className="divide-y divide-[var(--ql-border)]">
        {fills.map((fill) => (
          <tr key={fill.id}>
            <td className="py-1.5 text-[var(--ql-muted)]">{fill.executed_at.slice(11, 19)}</td>
            <td className="py-1.5 font-semibold">{fill.symbol}</td>
            <td
              className={`py-1.5 font-semibold ${
                fill.side === 'BUY' ? 'text-[var(--accent-cyan)]' : 'text-[var(--accent-amber)]'
              }`}
            >
              {fill.side}
            </td>
            <td className="py-1.5">{fill.order_type}</td>
            <td className="py-1.5 text-right">{fill.qty.toFixed(4)}</td>
            <td className="py-1.5 text-right">{fill.fill_price.toFixed(2)}</td>
            <td className="py-1.5 text-right text-[var(--ql-muted)]">
              {fill.commission.toFixed(2)} / {fill.slippage_cost.toFixed(2)}
            </td>
            <td
              className={`py-1.5 text-right font-semibold ${
                fill.realized_pnl > 0
                  ? 'text-[var(--accent-cyan)]'
                  : fill.realized_pnl < 0
                    ? 'text-[var(--accent-amber)]'
                    : 'text-[var(--ql-muted)]'
              }`}
            >
              {fill.realized_pnl >= 0 ? '+' : ''}
              {fill.realized_pnl.toFixed(2)}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}
