"""Persistent backtest history, multi-run alignment comparison, and HTML/print reports."""

from __future__ import annotations

import csv
import html
import io
import json
import secrets
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import asc, desc, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts.router import db_session
from ..projects.models import BacktestRun, OrgMember, Project, ResearchIdea
from ..projects.router import require_project_role
from ..security import require_api_auth
from .analytics import (
    build_run_analytics,
    compute_monthly_heatmap_matrix,
)
from .analytics import (
    compute_monthly_returns as compute_monthly_returns,
)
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


def _svg_dual_polyline(
    *,
    primary: list[tuple[int, Decimal]],
    secondary: list[tuple[int, Decimal]],
    primary_label: str,
    secondary_label: str,
    primary_stroke: str,
    secondary_stroke: str,
    width: int = 760,
    height: int = 210,
) -> str:
    if len(primary) < 2:
        return (
            f'<svg viewBox="0 0 {width} {height}" width="100%" height="{height}">'
            '<text x="20" y="95" fill="currentColor" font-size="12">Insufficient data</text></svg>'
        )
    pad_l, pad_r, pad_t, pad_b = 54, 14, 24, 24
    inner_w = Decimal(str(width - pad_l - pad_r))
    inner_h = Decimal(str(height - pad_t - pad_b))
    all_vals = [p[1] for p in primary] + [p[1] for p in secondary]
    min_v = min(all_vals)
    max_v = max(all_vals)
    span = max(max_v - min_v, Decimal("0.0001"))

    def _pts(series: list[tuple[int, Decimal]]) -> str:
        n_minus_1 = Decimal(str(max(len(series) - 1, 1)))
        coords: list[str] = []
        for idx, (_ts, val) in enumerate(series):
            x = Decimal(str(pad_l)) + (Decimal(str(idx)) / n_minus_1) * inner_w
            y = Decimal(str(pad_t)) + ((max_v - val) / span) * inner_h
            coords.append(f"{x.quantize(_Q2)},{y.quantize(_Q2)}")
        return " ".join(coords)

    last_x = (Decimal(str(pad_l)) + inner_w).quantize(_Q2)
    base_y = (Decimal(str(pad_t)) + inner_h).quantize(_Q2)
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
        f'<text x="{pad_l + 6}" y="14" font-size="10" fill="{primary_stroke}">'
        f'&mdash; {html.escape(primary_label)}</text>'
        f'<text x="{pad_l + 150}" y="14" font-size="10" fill="{secondary_stroke}">'
        f'&mdash; {html.escape(secondary_label)}</text>'
        f'<polyline points="{_pts(secondary)}" fill="none" stroke="{secondary_stroke}" '
        'stroke-width="1.6" stroke-dasharray="4 3" />'
        f'<polyline points="{_pts(primary)}" fill="none" stroke="{primary_stroke}" '
        'stroke-width="2.2" />'
        "</svg>"
    )


def render_backtest_html_report(
    run: BacktestRun,
    *,
    theme: Literal["light", "dark", "print"] = "light",
    auto_print: bool = False,
    benchmark_override: str | None = None,
) -> str:
    """Render an offline, ARM64-safe self-contained HTML5 institutional tear-sheet report."""
    metrics = dict(run.metrics_json or {})
    eq_raw = list(run.equity_curve_json or [])
    dd_raw = list(run.drawdown_json or run.drawdown_series_json or [])
    trades = list(run.trades_json or [])
    taxes = dict(run.tax_breakdown_json or {})
    params = dict(run.params_json or {})
    analytics = build_run_analytics(
        equity_curve=eq_raw,
        drawdown_series=dd_raw,
        benchmark_symbol=benchmark_override or run.benchmark_symbol,
        strategy_symbol=run.symbol,
        timeframe=run.timeframe or "1h",
        n_trials=int(metrics.get("n_trials") or 1),
    )
    monthly = analytics["monthly_returns"]
    matrix = compute_monthly_heatmap_matrix(monthly)
    bench_overlay = analytics["benchmark_overlay"]
    rolling_sharpe = analytics["rolling_sharpe"]
    overfit = analytics["overfit"]

    bench_series = list(bench_overlay.get("series") or [])
    strat_b100 = [(int(p["timestamp"]), _dec(p["strategy"])) for p in bench_series]
    bench_b100 = [(int(p["timestamp"]), _dec(p["benchmark"])) for p in bench_series]
    dd_pts = [(int(p.get("timestamp", 0)), -abs(_dec(p.get("value")))) for p in dd_raw]
    rs_pts = [
        (int(p["timestamp"]), _dec(p["sharpe_30d"]))
        for p in rolling_sharpe
        if p.get("sharpe_30d") is not None
    ]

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

    eq_bench_svg = _svg_dual_polyline(
        primary=strat_b100,
        secondary=bench_b100,
        primary_label=f"Strategy ({run.symbol or 'STRAT'})",
        secondary_label=f"Benchmark ({bench_overlay['benchmark_symbol']})",
        primary_stroke=palette["emerald"],
        secondary_stroke=palette["blue"],
    )
    dd_svg = _svg_polyline(
        points=dd_pts,
        stroke=palette["crimson"],
        fill=palette["crimson"],
        zero_baseline=True,
    )
    rs_svg = _svg_polyline(
        points=rs_pts,
        stroke=palette["blue"],
        fill=palette["blue"],
        zero_baseline=True,
    )

    kpis = [
        ("Net Profit", f"{_dec(metrics.get('net_profit')).quantize(_Q2, rounding=ROUND_HALF_UP)}"),
        ("Total Return", f"{_dec(metrics.get('total_return_pct')).quantize(_Q2)}%"),
        ("Alpha (Ann.)", f"{_dec(bench_overlay.get('alpha_pct')).quantize(_Q2)}%"),
        ("Beta", f"{_dec(bench_overlay.get('beta')).quantize(_Q2)}"),
        ("Sharpe Ratio", f"{_dec(metrics.get('sharpe_ratio')).quantize(_Q2)}"),
        ("Info Ratio", f"{_dec(bench_overlay.get('information_ratio')).quantize(_Q2)}"),
        ("Max Drawdown", f"-{abs(_dec(metrics.get('max_drawdown_pct'))).quantize(_Q2)}%"),
        ("DSR Overfit Risk", str(overfit.get("risk_label", "MODERATE"))),
    ]
    kpi_html = "".join(
        f'<div class="kpi"><span class="lbl">{html.escape(k)}</span>'
        f'<strong class="val num">{html.escape(v)}</strong></div>'
        for k, v in kpis
    )

    month_headers = "".join(f"<th>M{m:02d}</th>" for m in range(1, 13)) + "<th>YTD</th>"
    month_rows = []
    for row in matrix.get("rows", []):
        cells = []
        for mo in range(1, 13):
            raw_val = row["months"].get(str(mo))
            if raw_val is None:
                cells.append('<td class="num muted">—</td>')
            else:
                val = _dec(raw_val)
                cls = "pos" if val >= _ZERO else "neg"
                cells.append(f'<td class="num {cls}">{html.escape(str(val))}%</td>')
        ytd_val = _dec(row.get("ytd_pct"))
        ytd_cls = "pos" if ytd_val >= _ZERO else "neg"
        cells.append(f'<td class="num {ytd_cls}">{html.escape(str(ytd_val))}%</td>')
        month_rows.append(f"<tr><th>{row['year']}</th>{''.join(cells)}</tr>")
    heatmap_html = "".join(month_rows) or '<tr><td colspan="14">No monthly buckets yet.</td></tr>'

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
    notes_html = (
        f'<section class="card"><h2>Strategy Notes</h2><p>{html.escape(run.notes)}</p></section>'
        if run.notes
        else ""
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
  <section class="card">
    <h2>Base-100 Equity vs Benchmark ({html.escape(str(bench_overlay['benchmark_symbol']))})</h2>
    {eq_bench_svg}
  </section>
  <section class="grid2">
    <div class="card"><h2>Rolling 30-Bar Sharpe</h2>{rs_svg}</div>
    <div class="card"><h2>Underwater Drawdown (%)</h2>{dd_svg}</div>
  </section>
  <section class="card">
    <h2>Overfitting Diagnostics (DSR &amp; PBO)</h2>
    <p class="sub">
      DSR Probability: <strong class="num">{html.escape(str(overfit['dsr_score']))}</strong> &bull;
      PBO Estimate: <strong class="num">{html.escape(str(overfit['pbo_score']))}</strong> &bull;
      Risk Assessment: <strong>{html.escape(str(overfit['risk_label']))}</strong> &bull;
      Trials Tested: <strong class="num">{html.escape(str(overfit['n_trials']))}</strong>
    </p>
  </section>
  {notes_html}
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
    aligned_drawdowns: list[dict[str, Any]] = []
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
        peak_norm = _HUNDRED
        norm_points: list[dict[str, Any]] = []
        dd_points: list[dict[str, Any]] = []
        for ts in timeline:
            if ts in by_ts:
                last_val = by_ts[ts]
            norm_val = (last_val / init_cap) * _HUNDRED if init_cap > _ZERO else _HUNDRED
            if norm_val > peak_norm:
                peak_norm = norm_val
            dd_val = (
                ((norm_val - peak_norm) / peak_norm) * _HUNDRED
                if peak_norm > _ZERO
                else _ZERO
            )
            norm_points.append({"timestamp": ts, "value": _json_num(norm_val, places=_Q4)})
            dd_points.append({"timestamp": ts, "value": _json_num(dd_val, places=_Q2)})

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
        aligned_drawdowns.append(
            {
                "run_id": run.id,
                "label": f"{run.symbol or 'RUN'} ({run.id[:8]})",
                "points": dd_points,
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
        "drawdowns": aligned_drawdowns,
        "winners": winners,
        "deltas": deltas,
    }


class CompareBacktestsRequest(BaseModel):
    run_ids: list[str] = Field(min_length=2, max_length=5)


class BacktestPatchRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    notes: str | None = Field(default=None, max_length=20_000)
    benchmark_symbol: str | None = Field(default=None, max_length=32)


class BacktestShareRequest(BaseModel):
    enabled: bool = True


async def _authorize_backtest_access(
    *,
    session: AsyncSession,
    run: BacktestRun,
    user_id: str | None,
    write: bool = False,
) -> None:
    if run.project_id:
        if not user_id:
            raise HTTPException(status_code=401, detail="Sign in to access project backtests.")
        await require_project_role(session, run.project_id, user_id, write=write)
        return
    if run.user_id and run.user_id != user_id:
        raise HTTPException(status_code=404, detail="Backtest run not found.")


def _run_summary_dict(run: BacktestRun) -> dict[str, Any]:
    metrics = dict(run.metrics_json or {})
    return {
        "id": run.id,
        "project_id": run.project_id,
        "user_id": run.user_id,
        "name": getattr(run, "name", None) or f"{run.symbol or 'STRAT'} ({run.timeframe or '1h'})",
        "notes": getattr(run, "notes", "") or "",
        "benchmark_symbol": getattr(run, "benchmark_symbol", None) or "BTCUSDT",
        "symbol": run.symbol or "UNKNOWN",
        "timeframe": run.timeframe or "1h",
        "commission_model": run.commission_model or "binance_spot",
        "india_segment": run.india_segment,
        "status": run.status,
        "sharpe": run.sharpe if run.sharpe is not None else metrics.get("sharpe_ratio"),
        "max_drawdown": (
            run.max_drawdown if run.max_drawdown is not None else metrics.get("max_drawdown_pct")
        ),
        "dsr_score": getattr(run, "dsr_score", None) or metrics.get("deflated_sharpe_ratio"),
        "pbo_score": getattr(run, "pbo_score", None),
        "is_shared": bool(getattr(run, "is_shared", False)),
        "share_token": getattr(run, "share_token", None),
        "total_return_pct": metrics.get("total_return_pct"),
        "profit_factor": metrics.get("profit_factor"),
        "win_rate_pct": metrics.get("win_rate_pct"),
        "total_trades": metrics.get("total_trades", 0),
        "created_at": run.created_at.isoformat(),
    }


def _build_run_detail_dict(
    run: BacktestRun,
    *,
    include_private: bool = True,
    benchmark_override: str | None = None,
) -> dict[str, Any]:
    metrics = dict(run.metrics_json or {})
    eq_raw = list(run.equity_curve_json or [])
    dd_raw = list(run.drawdown_json or run.drawdown_series_json or [])
    analytics = build_run_analytics(
        equity_curve=eq_raw,
        drawdown_series=dd_raw,
        benchmark_symbol=benchmark_override or getattr(run, "benchmark_symbol", None),
        strategy_symbol=run.symbol,
        timeframe=run.timeframe or "1h",
        n_trials=int(metrics.get("n_trials") or 1),
    )
    summary = _run_summary_dict(run)
    if not include_private:
        summary.pop("user_id", None)
        summary.pop("project_id", None)
    return {
        **summary,
        "params": run.params_json or {},
        "metrics": metrics,
        "equity_curve": eq_raw,
        "drawdown_series": dd_raw,
        "rolling_sharpe": list(run.rolling_sharpe_json or analytics["rolling_sharpe"]),
        "monthly_returns": list(run.monthly_returns_json or analytics["monthly_returns"]),
        "monthly_matrix": analytics["monthly_matrix"],
        "benchmark_overlay": analytics["benchmark_overlay"],
        "overfit": analytics["overfit"],
        "orders": list(run.orders_json or []),
        "trades": run.trades_json or [],
        "tax_breakdown": run.tax_breakdown_json or {},
        "logs": run.logs_json or [],
        "logs_text": getattr(run, "logs_text", "") or "\n".join(run.logs_json or []),
    }


@router.get("/api/projects/{project_id}/backtests", dependencies=[Depends(require_api_auth)])
async def list_project_backtests(
    project_id: str,
    request: Request,
    session: DbSession,
    limit: int = Query(default=100, ge=1, le=200),
) -> list[dict[str, Any]]:
    user_id = getattr(request.state, "user_id", None)
    if not user_id:
        raise HTTPException(status_code=401, detail="Sign in to view project backtests.")
    await require_project_role(session, project_id, str(user_id), write=False)
    rows = (
        await session.scalars(
            select(BacktestRun)
            .where(BacktestRun.project_id == project_id)
            .order_by(desc(BacktestRun.created_at))
            .limit(limit)
        )
    ).all()
    return [_run_summary_dict(r) for r in rows]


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
            or needle in (r.name or "").lower()
            or needle in (r.commission_model or "").lower()
            or needle in r.id.lower()
        ]
    return [_run_summary_dict(r) for r in rows]


@router.get("/api/backtests/{run_id}", dependencies=[Depends(require_api_auth)])
async def get_backtest_run(
    run_id: str,
    request: Request,
    session: DbSession,
    benchmark: str | None = Query(default=None, max_length=32),
) -> dict[str, Any]:
    run = await session.get(BacktestRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Backtest run not found.")
    user_id = getattr(request.state, "user_id", None)
    await _authorize_backtest_access(session=session, run=run, user_id=user_id)
    return _build_run_detail_dict(run, include_private=True, benchmark_override=benchmark)


@router.patch("/api/backtests/{run_id}", dependencies=[Depends(require_api_auth)])
async def update_backtest_run(
    run_id: str,
    payload: BacktestPatchRequest,
    request: Request,
    session: DbSession,
) -> dict[str, Any]:
    run = await session.get(BacktestRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Backtest run not found.")
    user_id = getattr(request.state, "user_id", None)
    await _authorize_backtest_access(session=session, run=run, user_id=user_id, write=True)

    if payload.name is not None:
        clean = payload.name.strip()
        if not clean:
            raise HTTPException(status_code=422, detail="Backtest name cannot be blank.")
        run.name = clean
    if payload.notes is not None:
        run.notes = payload.notes
    if payload.benchmark_symbol is not None and payload.benchmark_symbol.strip():
        run.benchmark_symbol = payload.benchmark_symbol.strip().upper()
    await session.commit()
    await session.refresh(run)
    return _build_run_detail_dict(run, include_private=True)


@router.delete("/api/backtests/{run_id}", dependencies=[Depends(require_api_auth)])
async def delete_backtest_run(
    run_id: str,
    request: Request,
    session: DbSession,
) -> dict[str, Any]:
    run = await session.get(BacktestRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Backtest run not found.")
    user_id = getattr(request.state, "user_id", None)
    await _authorize_backtest_access(session=session, run=run, user_id=user_id, write=True)
    await session.execute(
        update(ResearchIdea)
        .where(ResearchIdea.latest_backtest_id == run_id)
        .values(latest_backtest_id=None)
    )
    await session.delete(run)
    await session.commit()
    return {"deleted": True}


@router.post("/api/backtests/{run_id}/share", dependencies=[Depends(require_api_auth)])
async def share_backtest_run(
    run_id: str,
    request: Request,
    session: DbSession,
    payload: BacktestShareRequest | None = None,
) -> dict[str, Any]:
    run = await session.get(BacktestRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Backtest run not found.")
    user_id = getattr(request.state, "user_id", None)
    await _authorize_backtest_access(session=session, run=run, user_id=user_id, write=True)

    enabled = payload.enabled if payload is not None else not bool(run.is_shared)
    run.is_shared = enabled
    if enabled and not run.share_token:
        run.share_token = secrets.token_urlsafe(18)
    elif not enabled:
        run.share_token = None
    await session.commit()
    await session.refresh(run)
    return {
        "id": run.id,
        "is_shared": bool(run.is_shared),
        "share_token": run.share_token,
    }


@router.get("/api/share/backtest/{share_token}")
async def get_shared_backtest(
    share_token: str,
    session: DbSession,
) -> dict[str, Any]:
    run = await session.scalar(
        select(BacktestRun).where(
            BacktestRun.share_token == share_token.strip(),
            BacktestRun.is_shared.is_(True),
        )
    )
    if run is None:
        raise HTTPException(status_code=404, detail="Shared backtest not found or link revoked.")
    return _build_run_detail_dict(run, include_private=False)


@router.get("/api/backtests/{run_id}/trades/export", dependencies=[Depends(require_api_auth)])
async def export_backtest_trades_csv(
    run_id: str,
    request: Request,
    session: DbSession,
    format: Literal["csv"] = Query(default="csv"),
    symbol: str | None = Query(default=None),
    side: Literal["ALL", "LONG", "SHORT"] = Query(default="ALL"),
    outcome: Literal["all", "win", "loss"] = Query(default="all"),
) -> Response:
    _ = format
    run = await session.get(BacktestRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Backtest run not found.")
    user_id = getattr(request.state, "user_id", None)
    await _authorize_backtest_access(session=session, run=run, user_id=user_id)

    trades = list(run.trades_json or [])
    if symbol and symbol.strip():
        sym_up = symbol.strip().upper()
        trades = [t for t in trades if str(t.get("symbol", "")).upper() == sym_up]
    if side != "ALL":
        trades = [t for t in trades if str(t.get("side", "")).upper() == side]
    if outcome == "win":
        trades = [t for t in trades if _dec(t.get("net_pnl")) > _ZERO]
    elif outcome == "loss":
        trades = [t for t in trades if _dec(t.get("net_pnl")) < _ZERO]

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(
        [
            "trade_id",
            "symbol",
            "side",
            "qty",
            "entry_price",
            "exit_price",
            "entry_time",
            "exit_time",
            "commission",
            "net_pnl",
        ]
    )
    for t in trades:
        writer.writerow(
            [
                t.get("trade_id", ""),
                t.get("symbol", ""),
                t.get("side", ""),
                str(_dec(t.get("qty")).quantize(_Q4)),
                str(_dec(t.get("entry_price")).quantize(_Q2)),
                str(_dec(t.get("exit_price")).quantize(_Q2)),
                t.get("entry_time", ""),
                t.get("exit_time", ""),
                str(_dec(t.get("commission")).quantize(_Q2)),
                str(_dec(t.get("net_pnl")).quantize(_Q2)),
            ]
        )

    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="quantloom-trades-{run.id[:8]}.csv"'
        },
    )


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
    benchmark: str | None = Query(default=None, max_length=32),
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
        benchmark_override=benchmark,
    )
    headers = (
        {"Content-Disposition": f'attachment; filename="quantloom-report-{run.id[:8]}.html"'}
        if format == "html"
        else {}
    )
    return HTMLResponse(content=html_doc, headers=headers)
