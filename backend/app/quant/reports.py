"""Persistent backtest history, multi-run alignment comparison, and HTML/print reports."""

from __future__ import annotations

import html
import json
from collections import defaultdict
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import asc, desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts.router import db_session
from ..projects.models import BacktestRun, OrgMember, Project
from ..projects.router import require_project_role
from ..security import require_api_auth
from .india_charges import calculate_india_charges

router = APIRouter(tags=["backtest-reports"])
DbSession = Annotated[AsyncSession, Depends(db_session)]

_ZERO = Decimal("0")
_ONE = Decimal("1")
_HUNDRED = Decimal("100")
_Q2 = Decimal("0.01")
_Q4 = Decimal("0.0001")


def _dec(value: Any, *, default: Decimal = _ZERO) -> Decimal:
    """Convert numeric inputs safely into exact Decimal."""
    if value is None:
        return default
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return default


def _json_num(value: Decimal, *, places: Decimal = _Q4) -> int | float:
    return json.loads(str(value.quantize(places, rounding=ROUND_HALF_UP)))  # type: ignore[no-any-return]


def _resolve_india_segment(commission_model: str, india_segment: str | None) -> str | None:
    if india_segment:
        return india_segment.strip().upper()
    if commission_model == "kotak_neo_equity":
        return "NSE_EQ_CNC"
    if commission_model == "kotak_neo_fno":
        return "NFO_FUT"
    return None


def compute_statutory_tax_breakdown(
    *,
    fills: list[dict[str, Any]],
    commission_model: str,
    india_segment: str | None = None,
    slippage_bps: Any = 0,
    maker_fee_bps: Any = None,
    taker_fee_bps: Any = None,
    funding_rate_bps: Any = 0,
) -> dict[str, Any]:
    """Compute exact Decimal fee & statutory tax breakdown for a backtest run."""
    resolved_seg = _resolve_india_segment(commission_model, india_segment)
    gross_notional = _ZERO
    total_commission = _ZERO
    total_slippage = _ZERO
    brokerage = _ZERO
    stt = _ZERO
    exchange_txn = _ZERO
    sebi_fee = _ZERO
    stamp_duty = _ZERO
    gst = _ZERO

    for fill in fills:
        qty_d = _dec(fill.get("qty"))
        px_d = _dec(fill.get("price"))
        notional_d = qty_d * px_d
        gross_notional += notional_d
        total_commission += _dec(fill.get("commission"))
        total_slippage += _dec(fill.get("slippage_cost"))
        if resolved_seg is not None and notional_d > _ZERO:
            side = str(fill.get("side", "BUY")).upper()
            charges = calculate_india_charges(
                segment=resolved_seg,
                side="SELL" if side == "SELL" else "BUY",
                notional=notional_d,
            )
            brokerage += charges.brokerage
            stt += charges.stt
            exchange_txn += charges.exchange_txn
            sebi_fee += charges.sebi_fee
            stamp_duty += charges.stamp_duty
            gst += charges.gst

    if resolved_seg is not None:
        total_statutory = brokerage + stt + exchange_txn + sebi_fee + stamp_duty + gst
        return {
            "regime": "INDIA_SEBI_APR_2026",
            "currency": "INR",
            "commission_model": commission_model,
            "india_segment": resolved_seg,
            "fill_count": len(fills),
            "gross_turnover": str(gross_notional.quantize(_Q2, rounding=ROUND_HALF_UP)),
            "brokerage": str(brokerage.quantize(_Q2, rounding=ROUND_HALF_UP)),
            "stt": str(stt.quantize(_Q2, rounding=ROUND_HALF_UP)),
            "exchange_txn": str(exchange_txn.quantize(_Q2, rounding=ROUND_HALF_UP)),
            "sebi_fee": str(sebi_fee.quantize(_Q2, rounding=ROUND_HALF_UP)),
            "stamp_duty": str(stamp_duty.quantize(_Q2, rounding=ROUND_HALF_UP)),
            "gst": str(gst.quantize(_Q2, rounding=ROUND_HALF_UP)),
            "total_taxes_and_fees": str(total_statutory.quantize(_Q2, rounding=ROUND_HALF_UP)),
            "engine_commission": str(total_commission.quantize(_Q2, rounding=ROUND_HALF_UP)),
            "slippage_cost": str(total_slippage.quantize(_Q2, rounding=ROUND_HALF_UP)),
        }

    return {
        "regime": "BINANCE_FEE_SCHEDULE" if "binance" in commission_model else "CUSTOM_COMMISSION",
        "currency": "USDT",
        "commission_model": commission_model,
        "india_segment": None,
        "fill_count": len(fills),
        "gross_turnover": str(gross_notional.quantize(_Q2, rounding=ROUND_HALF_UP)),
        "brokerage": str(total_commission.quantize(_Q2, rounding=ROUND_HALF_UP)),
        "stt": "0.00",
        "exchange_txn": "0.00",
        "sebi_fee": "0.00",
        "stamp_duty": "0.00",
        "gst": "0.00",
        "total_taxes_and_fees": str(total_commission.quantize(_Q2, rounding=ROUND_HALF_UP)),
        "engine_commission": str(total_commission.quantize(_Q2, rounding=ROUND_HALF_UP)),
        "slippage_cost": str(total_slippage.quantize(_Q2, rounding=ROUND_HALF_UP)),
        "slippage_bps": str(_dec(slippage_bps)),
        "maker_fee_bps": str(_dec(maker_fee_bps)) if maker_fee_bps is not None else None,
        "taker_fee_bps": str(_dec(taker_fee_bps)) if taker_fee_bps is not None else None,
        "funding_rate_bps": str(_dec(funding_rate_bps)),
    }


def compute_monthly_returns(equity_curve: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Aggregate UTC monthly returns strictly in Decimal for heatmap rendering."""
    if not equity_curve:
        return []
    ordered = sorted(equity_curve, key=lambda pt: int(pt.get("timestamp", 0)))
    buckets: dict[tuple[int, int], list[Decimal]] = defaultdict(list)
    for pt in ordered:
        ts = int(pt.get("timestamp", 0))
        dt = datetime.fromtimestamp(ts, tz=UTC)
        buckets[(dt.year, dt.month)].append(_dec(pt.get("value")))

    rows: list[dict[str, Any]] = []
    prev_end: Decimal | None = None
    for year, month in sorted(buckets):
        vals = buckets[(year, month)]
        start_val = prev_end if prev_end is not None and prev_end > _ZERO else vals[0]
        end_val = vals[-1]
        pct = ((end_val - start_val) / start_val * _HUNDRED) if start_val > _ZERO else _ZERO
        prev_end = end_val
        rows.append(
            {
                "year": year,
                "month": month,
                "return_pct": _json_num(pct, places=_Q2),
            }
        )
    return rows


def _svg_polyline(
    *,
    points: list[tuple[int, Decimal]],
    width: int = 760,
    height: int = 190,
    stroke: str,
    fill: str,
    zero_baseline: bool = False,
) -> str:
    if len(points) < 2:
        return (
            f'<svg viewBox="0 0 {width} {height}" width="100%" height="{height}">'
            f'<text x="20" y="95" fill="currentColor" font-size="12">Insufficient data</text></svg>'
        )
    pad_l, pad_r, pad_t, pad_b = 54, 14, 16, 24
    inner_w = Decimal(str(width - pad_l - pad_r))
    inner_h = Decimal(str(height - pad_t - pad_b))
    vals = [p[1] for p in points]
    min_v = min(vals)
    max_v = max(vals)
    if zero_baseline:
        min_v = min(min_v, _ZERO)
        max_v = max(max_v, _ZERO)
    span = max(max_v - min_v, Decimal("0.0001"))

    n_minus_1 = Decimal(str(max(len(points) - 1, 1)))
    coords: list[str] = []
    for idx, (_ts, val) in enumerate(points):
        x = Decimal(str(pad_l)) + (Decimal(str(idx)) / n_minus_1) * inner_w
        y = Decimal(str(pad_t)) + ((max_v - val) / span) * inner_h
        coords.append(f"{x.quantize(_Q2)},{y.quantize(_Q2)}")

    first_x = Decimal(str(pad_l)).quantize(_Q2)
    last_x = (Decimal(str(pad_l)) + inner_w).quantize(_Q2)
    base_y = (Decimal(str(pad_t)) + inner_h).quantize(_Q2)
    area_pts = f"{first_x},{base_y} " + " ".join(coords) + f" {last_x},{base_y}"
    line_pts = " ".join(coords)
    min_lbl = html.escape(str(min_v.quantize(_Q2, rounding=ROUND_HALF_UP)))
    max_lbl = html.escape(str(max_v.quantize(_Q2, rounding=ROUND_HALF_UP)))

    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" height="{height}" '
        'xmlns="http://www.w3.org/2000/svg" role="img">'
        f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{base_y}" '
        'stroke="var(--border)" stroke-width="1" />'
        f'<line x1="{pad_l}" y1="{base_y}" x2="{last_x}" y2="{base_y}" '
        'stroke="var(--border)" stroke-width="1" />'
        f'<text x="4" y="{pad_t + 10}" font-size="10" fill="var(--muted)">{max_lbl}</text>'
        f'<text x="4" y="{base_y}" font-size="10" fill="var(--muted)">{min_lbl}</text>'
        f'<polygon points="{area_pts}" fill="{fill}" opacity="0.16" />'
        f'<polyline points="{line_pts}" fill="none" stroke="{stroke}" stroke-width="2" />'
        "</svg>"
    )


def render_backtest_html_report(
    run: BacktestRun,
    *,
    theme: Literal["light", "dark", "print"] = "light",
    auto_print: bool = False,
) -> str:
    """Render an offline, ARM64-safe self-contained HTML5 institutional tear-sheet report."""
    metrics = dict(run.metrics_json or {})
    eq_raw = list(run.equity_curve_json or [])
    dd_raw = list(run.drawdown_series_json or [])
    trades = list(run.trades_json or [])
    taxes = dict(run.tax_breakdown_json or {})
    params = dict(run.params_json or {})
    monthly = compute_monthly_returns(eq_raw)

    eq_pts = [(int(p.get("timestamp", 0)), _dec(p.get("value"))) for p in eq_raw]
    dd_pts = [(int(p.get("timestamp", 0)), -abs(_dec(p.get("value")))) for p in dd_raw]

    if theme == "dark":
        palette = {
            "bg": "#090B0E",
            "surface": "#101318",
            "elev": "#161B22",
            "border": "#1E242D",
            "text": "#F3F5F8",
            "muted": "#8A94A6",
            "emerald": "#10B981",
            "crimson": "#EF4444",
            "blue": "#3B82F6",
        }
    else:
        palette = {
            "bg": "#FFFFFF" if theme == "print" else "#F7F8FA",
            "surface": "#FFFFFF",
            "elev": "#EEF1F5",
            "border": "#DCE2EA",
            "text": "#0F172A",
            "muted": "#475569",
            "emerald": "#059669",
            "crimson": "#DC2626",
            "blue": "#2563EB",
        }

    eq_svg = _svg_polyline(
        points=eq_pts,
        stroke=palette["emerald"],
        fill=palette["emerald"],
    )
    dd_svg = _svg_polyline(
        points=dd_pts,
        stroke=palette["crimson"],
        fill=palette["crimson"],
        zero_baseline=True,
    )

    kpis = [
        ("Net Profit", f"{_dec(metrics.get('net_profit')).quantize(_Q2, rounding=ROUND_HALF_UP)}"),
        ("Total Return", f"{_dec(metrics.get('total_return_pct')).quantize(_Q2)}%"),
        ("CAGR", f"{_dec(metrics.get('cagr_pct')).quantize(_Q2)}%"),
        ("Sharpe Ratio", f"{_dec(metrics.get('sharpe_ratio')).quantize(_Q2)}"),
        ("Sortino Ratio", f"{_dec(metrics.get('sortino_ratio')).quantize(_Q2)}"),
        ("Max Drawdown", f"-{abs(_dec(metrics.get('max_drawdown_pct'))).quantize(_Q2)}%"),
        ("Win Rate", f"{_dec(metrics.get('win_rate_pct')).quantize(_Q2)}%"),
        ("Profit Factor", f"{_dec(metrics.get('profit_factor')).quantize(_Q2)}"),
    ]
    kpi_html = "".join(
        f'<div class="kpi"><span class="lbl">{html.escape(k)}</span>'
        f'<strong class="val num">{html.escape(v)}</strong></div>'
        for k, v in kpis
    )

    years = sorted({m["year"] for m in monthly})
    month_lookup = {(m["year"], m["month"]): _dec(m["return_pct"]) for m in monthly}
    month_headers = "".join(f"<th>M{m:02d}</th>" for m in range(1, 13))
    month_rows = []
    for yr in years:
        cells = []
        for mo in range(1, 13):
            val = month_lookup.get((yr, mo))
            if val is None:
                cells.append('<td class="num muted">—</td>')
            else:
                cls = "pos" if val >= _ZERO else "neg"
                cells.append(f'<td class="num {cls}">{html.escape(str(val))}%</td>')
        month_rows.append(f"<tr><th>{yr}</th>{''.join(cells)}</tr>")
    heatmap_html = "".join(month_rows) or '<tr><td colspan="13">No monthly buckets yet.</td></tr>'

    tax_rows = "".join(
        f"<tr><td>{html.escape(str(label))}</td>"
        f'<td class="num">{html.escape(str(taxes.get(key, "0.00")))}</td></tr>'
        for label, key in (
            ("Tax / Fee Regime", "regime"),
            (
                "Segment / Model",
                "india_segment" if taxes.get("india_segment") else "commission_model",
            ),
            ("Currency", "currency"),
            ("Gross Turnover", "gross_turnover"),
            ("Brokerage / Exchange Fee", "brokerage"),
            ("STT (Apr 2026)", "stt"),
            ("Exchange Txn Charge", "exchange_txn"),
            ("SEBI Turnover Fee", "sebi_fee"),
            ("Stamp Duty (Buy-Side)", "stamp_duty"),
            ("GST (18%)", "gst"),
            ("Total Statutory Charges", "total_taxes_and_fees"),
            ("Slippage Cost", "slippage_cost"),
        )
    )

    trade_rows = "".join(
        f"<tr><td class=\"num\">#{html.escape(str(t.get('trade_id', '')))}</td>"
        f"<td>{html.escape(str(t.get('symbol', '')))}</td>"
        f"<td>{html.escape(str(t.get('side', '')))}</td>"
        f"<td class=\"num\">{html.escape(str(_dec(t.get('qty')).quantize(_Q4)))}</td>"
        f"<td class=\"num\">{html.escape(str(_dec(t.get('entry_price')).quantize(_Q2)))}</td>"
        f"<td class=\"num\">{html.escape(str(_dec(t.get('exit_price')).quantize(_Q2)))}</td>"
        f"<td class=\"num\">{html.escape(str(_dec(t.get('commission')).quantize(_Q2)))}</td>"
        f'<td class="num {"pos" if _dec(t.get("net_pnl")) >= _ZERO else "neg"}">'
        f"{html.escape(str(_dec(t.get('net_pnl')).quantize(_Q2)))}</td></tr>"
        for t in trades[:120]
    ) or '<tr><td colspan="8">No closed round-trip trades executed in this run.</td></tr>'

    param_badges = " ".join(
        f'<span class="badge">{html.escape(str(k))}: {html.escape(str(v))}</span>'
        for k, v in params.items()
    )
    print_hook = (
        "<script>window.addEventListener('load',()=>{setTimeout(()=>window.print(),150);});</script>"
        if auto_print
        else ""
    )

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>QuantLoom Report —
{html.escape(run.symbol or 'STRATEGY')} ({html.escape(run.id[:8])})</title>
<style>
:root{{--bg:{palette['bg']};--surface:{palette['surface']};--elev:{palette['elev']};
--border:{palette['border']};--text:{palette['text']};--muted:{palette['muted']};
--emerald:{palette['emerald']};--crimson:{palette['crimson']};--blue:{palette['blue']}}}
*{{box-sizing:border-box}}
body{{margin:0;padding:24px;background:var(--bg);color:var(--text);
font-family:Inter,system-ui,-apple-system,sans-serif;font-size:13px;line-height:1.5}}
.wrap{{max-width:1060px;margin:0 auto;display:grid;gap:18px}}
.hdr{{display:flex;justify-content:space-between;align-items:flex-end;
border-bottom:1px solid var(--border);padding-bottom:12px;gap:12px;flex-wrap:wrap}}
.brand{{font-weight:700;font-size:18px;letter-spacing:-0.02em}}
.sub{{color:var(--muted);font-size:12px}}
.num{{font-family:'JetBrains Mono',ui-monospace,monospace;font-variant-numeric:tabular-nums}}
.kpis{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px}}
.kpi{{background:var(--surface);border:1px solid var(--border);border-radius:8px;padding:10px 12px}}
.kpi .lbl{{display:block;font-size:11px;color:var(--muted);
text-transform:uppercase;letter-spacing:.05em}}
.kpi .val{{font-size:16px;font-weight:700}}
.card{{background:var(--surface);border:1px solid var(--border);border-radius:8px;padding:14px}}
.card h2{{margin:0 0 10px;font-size:13px;text-transform:uppercase;
letter-spacing:.06em;color:var(--muted)}}
.grid2{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}}
table{{width:100%;border-collapse:collapse;font-size:12px}}
th,td{{padding:6px 8px;border-bottom:1px solid var(--border);text-align:left}}
th{{color:var(--muted);font-weight:600;background:var(--elev)}}
.pos{{color:var(--emerald);font-weight:600}}
.neg{{color:var(--crimson);font-weight:600}}
.badge{{display:inline-block;padding:2px 8px;margin:2px;border-radius:4px;
background:var(--elev);border:1px solid var(--border);
font-family:ui-monospace,monospace;font-size:11px}}
.print-btn{{padding:6px 12px;border-radius:6px;border:1px solid var(--border);
background:var(--blue);color:#fff;font-size:12px;font-weight:600;cursor:pointer}}
@media print{{@page{{size:A4;margin:12mm}}body{{padding:0;background:#fff;color:#0F172A}}
.no-print{{display:none}}.card,.kpi{{break-inside:avoid}}}}
</style>
{print_hook}
</head>
<body>
<div class="wrap">
  <header class="hdr">
    <div>
      <div class="brand">QuantLoom — Institutional Quantitative Tear Sheet</div>
      <div class="sub">Run <span class="num">{html.escape(run.id)}</span> &bull;
      {html.escape(run.symbol or '—')} ({html.escape(run.timeframe or '1h')}) &bull;
      {html.escape(run.created_at.isoformat())}</div>
    </div>
    <div class="no-print">
      <button class="print-btn" onclick="window.print()">Print / Save PDF</button>
    </div>
  </header>
  <div>{param_badges}</div>
  <section class="kpis">{kpi_html}</section>
  <section class="grid2">
    <div class="card"><h2>Equity Curve</h2>{eq_svg}</div>
    <div class="card"><h2>Underwater Drawdown (%)</h2>{dd_svg}</div>
  </section>
  <section class="card">
    <h2>Monthly Returns Heatmap (%)</h2>
    <table><thead><tr><th>Year</th>{month_headers}</tr></thead>
    <tbody>{heatmap_html}</tbody></table>
  </section>
  <section class="card">
    <h2>Statutory Fee &amp; Tax Breakdown (Decimal)</h2>
    <table><thead><tr><th>Component</th><th>Amount</th></tr></thead>
    <tbody>{tax_rows}</tbody></table>
  </section>
  <section class="card">
    <h2>Round-Trip Trade Ledger (Showing up to 120 trades)</h2>
    <table><thead><tr><th>ID</th><th>Symbol</th><th>Side</th><th>Qty</th>
    <th>Entry</th><th>Exit</th><th>Fee</th><th>Net PnL</th></tr></thead>
    <tbody>{trade_rows}</tbody></table>
  </section>
  <footer class="sub">&copy; 2026 Om Bhalodia &bull;
  QuantLoom Deterministic Report (t &rarr; t+1 zero-lookahead)</footer>
</div>
</body>
</html>"""


def align_and_compare_runs(runs: list[BacktestRun]) -> dict[str, Any]:
    """Align 2-5 BacktestRun equity curves onto Base-100 timeline and compute deltas."""
    timeline = sorted(
        {
            int(pt.get("timestamp", 0))
            for run in runs
            for pt in (run.equity_curve_json or [])
        }
    )

    aligned_series: list[dict[str, Any]] = []
    summaries: list[dict[str, Any]] = []
    metric_specs = [
        ("total_return_pct", True),
        ("sharpe_ratio", True),
        ("sortino_ratio", True),
        ("calmar_ratio", True),
        ("profit_factor", True),
        ("win_rate_pct", True),
        ("max_drawdown_pct", False),  # smaller drawdown wins
        ("net_profit", True),
    ]

    for run in runs:
        raw_curve = sorted(run.equity_curve_json or [], key=lambda p: int(p.get("timestamp", 0)))
        metrics = dict(run.metrics_json or {})
        init_cap = _dec(metrics.get("initial_capital"), default=_ONE)
        if init_cap <= _ZERO:
            init_cap = _dec(raw_curve[0]["value"], default=_ONE) if raw_curve else _ONE

        by_ts: dict[int, Decimal] = {}
        for pt in raw_curve:
            by_ts[int(pt.get("timestamp", 0))] = _dec(pt.get("value"), default=init_cap)

        last_val = init_cap
        norm_points: list[dict[str, Any]] = []
        for ts in timeline:
            if ts in by_ts:
                last_val = by_ts[ts]
            norm_val = (last_val / init_cap) * _HUNDRED if init_cap > _ZERO else _HUNDRED
            norm_points.append({"timestamp": ts, "value": _json_num(norm_val, places=_Q4)})

        cagr = _dec(metrics.get("cagr_pct"))
        max_dd = abs(_dec(metrics.get("max_drawdown_pct")))
        calmar = (cagr / max_dd) if max_dd > Decimal("0.01") else cagr
        summaries.append(
            {
                "run_id": run.id,
                "symbol": run.symbol,
                "timeframe": run.timeframe,
                "commission_model": run.commission_model,
                "created_at": run.created_at.isoformat(),
                "total_return_pct": _json_num(_dec(metrics.get("total_return_pct")), places=_Q2),
                "sharpe_ratio": _json_num(_dec(metrics.get("sharpe_ratio")), places=_Q2),
                "sortino_ratio": _json_num(_dec(metrics.get("sortino_ratio")), places=_Q2),
                "calmar_ratio": _json_num(calmar, places=_Q2),
                "profit_factor": _json_num(_dec(metrics.get("profit_factor")), places=_Q2),
                "win_rate_pct": _json_num(_dec(metrics.get("win_rate_pct")), places=_Q2),
                "max_drawdown_pct": _json_num(max_dd, places=_Q2),
                "net_profit": _json_num(_dec(metrics.get("net_profit")), places=_Q2),
                "total_trades": int(metrics.get("total_trades", 0) or 0),
            }
        )
        aligned_series.append(
            {
                "run_id": run.id,
                "label": f"{run.symbol or 'RUN'} ({run.id[:8]})",
                "points": norm_points,
            }
        )

    baseline = summaries[0]
    winners: dict[str, str] = {}
    deltas: list[dict[str, Any]] = []
    for metric_key, higher_is_better in metric_specs:
        best = max(
            summaries,
            key=lambda s: _dec(s[metric_key]) if higher_is_better else -_dec(s[metric_key]),
        )
        winners[metric_key] = str(best["run_id"])
        base_val = _dec(baseline[metric_key])
        deltas.append(
            {
                "metric": metric_key,
                "winner_run_id": best["run_id"],
                "values": {
                    s["run_id"]: {
                        "value": s[metric_key],
                        "delta": _json_num(_dec(s[metric_key]) - base_val, places=_Q2),
                    }
                    for s in summaries
                },
            }
        )

    return {
        "timestamps": timeline,
        "runs": summaries,
        "series": aligned_series,
        "winners": winners,
        "deltas": deltas,
    }


class CompareBacktestsRequest(BaseModel):
    run_ids: list[str] = Field(min_length=2, max_length=5)


async def _authorize_backtest_access(
    *,
    session: AsyncSession,
    run: BacktestRun,
    user_id: str | None,
) -> None:
    if run.project_id:
        if not user_id:
            raise HTTPException(status_code=401, detail="Sign in to access project backtests.")
        await require_project_role(session, run.project_id, user_id, write=False)
        return
    if run.user_id and run.user_id != user_id:
        raise HTTPException(status_code=404, detail="Backtest run not found.")


def _run_summary_dict(run: BacktestRun) -> dict[str, Any]:
    metrics = dict(run.metrics_json or {})
    return {
        "id": run.id,
        "project_id": run.project_id,
        "user_id": run.user_id,
        "symbol": run.symbol or "UNKNOWN",
        "timeframe": run.timeframe or "1h",
        "commission_model": run.commission_model or "binance_spot",
        "india_segment": run.india_segment,
        "status": run.status,
        "sharpe": run.sharpe if run.sharpe is not None else metrics.get("sharpe_ratio"),
        "max_drawdown": (
            run.max_drawdown if run.max_drawdown is not None else metrics.get("max_drawdown_pct")
        ),
        "total_return_pct": metrics.get("total_return_pct"),
        "profit_factor": metrics.get("profit_factor"),
        "win_rate_pct": metrics.get("win_rate_pct"),
        "total_trades": metrics.get("total_trades", 0),
        "created_at": run.created_at.isoformat(),
    }


@router.get("/api/backtests", dependencies=[Depends(require_api_auth)])
async def list_backtest_runs(
    request: Request,
    session: DbSession,
    project_id: str | None = Query(default=None),
    symbol: str | None = Query(default=None),
    search: str | None = Query(default=None),
    sort_by: Literal["created_at", "sharpe", "max_drawdown"] = Query(default="created_at"),
    order: Literal["asc", "desc"] = Query(default="desc"),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[dict[str, Any]]:
    user_id = getattr(request.state, "user_id", None)
    if project_id:
        if not user_id:
            raise HTTPException(status_code=401, detail="Sign in to view project backtests.")
        await require_project_role(session, project_id, str(user_id), write=False)

    col_map = {
        "created_at": BacktestRun.created_at,
        "sharpe": BacktestRun.sharpe,
        "max_drawdown": BacktestRun.max_drawdown,
    }
    order_fn = asc if order == "asc" else desc
    stmt = select(BacktestRun).order_by(order_fn(col_map[sort_by])).limit(limit)
    if project_id:
        stmt = stmt.where(BacktestRun.project_id == project_id)
    elif user_id:
        org_ids = select(OrgMember.org_id).where(OrgMember.user_id == user_id)
        accessible_projects = select(Project.id).where(
            (Project.owner_id == user_id) | Project.org_id.in_(org_ids)
        )
        stmt = stmt.where(
            (BacktestRun.user_id == user_id)
            | BacktestRun.user_id.is_(None)
            | BacktestRun.project_id.in_(accessible_projects)
        )
    else:
        stmt = stmt.where(BacktestRun.user_id.is_(None))

    if symbol:
        stmt = stmt.where(BacktestRun.symbol == symbol.strip().upper())

    rows = (await session.scalars(stmt)).all()
    if search:
        needle = search.strip().lower()
        rows = [
            r
            for r in rows
            if needle in (r.symbol or "").lower()
            or needle in (r.commission_model or "").lower()
            or needle in r.id.lower()
        ]
    return [_run_summary_dict(r) for r in rows]


@router.get("/api/backtests/{run_id}", dependencies=[Depends(require_api_auth)])
async def get_backtest_run(
    run_id: str,
    request: Request,
    session: DbSession,
) -> dict[str, Any]:
    run = await session.get(BacktestRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Backtest run not found.")
    user_id = getattr(request.state, "user_id", None)
    await _authorize_backtest_access(session=session, run=run, user_id=user_id)
    return {
        **_run_summary_dict(run),
        "params": run.params_json or {},
        "metrics": run.metrics_json or {},
        "equity_curve": run.equity_curve_json or [],
        "drawdown_series": run.drawdown_series_json or [],
        "trades": run.trades_json or [],
        "tax_breakdown": run.tax_breakdown_json or {},
        "logs": run.logs_json or [],
    }


@router.post("/api/backtests/compare", dependencies=[Depends(require_api_auth)])
async def compare_backtest_runs(
    payload: CompareBacktestsRequest,
    request: Request,
    session: DbSession,
) -> dict[str, Any]:
    unique_ids = list(dict.fromkeys(payload.run_ids))
    if len(unique_ids) < 2:
        raise HTTPException(status_code=422, detail="Select at least 2 distinct run IDs.")

    user_id = getattr(request.state, "user_id", None)
    runs: list[BacktestRun] = []
    for rid in unique_ids:
        row = await session.get(BacktestRun, rid)
        if row is None:
            raise HTTPException(status_code=404, detail=f"Backtest run '{rid}' not found.")
        await _authorize_backtest_access(session=session, run=row, user_id=user_id)
        runs.append(row)
    return align_and_compare_runs(runs)


@router.get("/api/backtests/{run_id}/report", dependencies=[Depends(require_api_auth)])
async def export_backtest_report(
    run_id: str,
    request: Request,
    session: DbSession,
    format: Literal["html", "pdf"] = Query(default="html"),
    theme: Literal["light", "dark", "print"] = Query(default="light"),
) -> HTMLResponse:
    run = await session.get(BacktestRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Backtest run not found.")
    user_id = getattr(request.state, "user_id", None)
    await _authorize_backtest_access(session=session, run=run, user_id=user_id)

    effective_theme: Literal["light", "dark", "print"] = "print" if format == "pdf" else theme
    html_doc = render_backtest_html_report(
        run,
        theme=effective_theme,
        auto_print=(format == "pdf"),
    )
    headers = (
        {"Content-Disposition": f'attachment; filename="quantloom-report-{run.id[:8]}.html"'}
        if format == "html"
        else {}
    )
    return HTMLResponse(content=html_doc, headers=headers)
