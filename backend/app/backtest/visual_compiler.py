"""Deterministic Visual Rule-Block -> QuantLoom Python Strategy Compiler.

Compiles structured no-code indicator, entry, exit, and position-sizing blocks
into clean, readable QuantLoom Strategy Python code validated by the AST sandbox.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from .sandbox import StrategyValidationError, collect_strategy_markers, validate_strategy_ast

_ID_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
_SYMBOL_RE = re.compile(r"^[A-Za-z0-9._:/-]{1,32}$")
_PRICE_FIELDS = {"close", "open", "high", "low", "volume"}

IndicatorKind = Literal["SMA", "EMA", "RSI", "ATR", "VWAP", "BB_UPPER", "BB_LOWER", "PRICE"]
ConditionOperator = Literal["cross_above", "cross_below", "gt", "gte", "lt", "lte"]
SizingMode = Literal["fixed_pct", "risk_atr", "equal_weight", "fixed_units"]


class VisualIndicator(BaseModel):
    id: str = Field(min_length=1, max_length=32)
    kind: IndicatorKind
    period: int = Field(default=14, ge=1, le=500)
    source: Literal["close", "open", "high", "low"] = "close"
    std_dev: Decimal = Field(default=Decimal("2.0"), gt=Decimal("0"), le=Decimal("5.0"))

    @model_validator(mode="after")
    def _validate_id(self) -> VisualIndicator:
        if not _ID_RE.match(self.id):
            raise ValueError(
                f"Invalid indicator id '{self.id}': use lowercase letters, digits, and underscores."
            )
        if self.id in _PRICE_FIELDS:
            raise ValueError(f"Indicator id '{self.id}' conflicts with reserved price field.")
        return self


class VisualCondition(BaseModel):
    left: str = Field(min_length=1, max_length=32)
    operator: ConditionOperator
    right: str = Field(min_length=1, max_length=32)


class VisualRuleGroup(BaseModel):
    combinator: Literal["AND", "OR"] = "AND"
    conditions: list[VisualCondition] = Field(min_length=1, max_length=16)


class VisualExitConfig(BaseModel):
    stop_loss_pct: Decimal | None = Field(default=None, gt=Decimal("0"), le=Decimal("95"))
    take_profit_pct: Decimal | None = Field(default=None, gt=Decimal("0"), le=Decimal("1000"))
    trailing_stop_pct: Decimal | None = Field(default=None, gt=Decimal("0"), le=Decimal("95"))
    exit_on_opposite_signal: bool = True
    indicator_exit: VisualRuleGroup | None = None


class VisualPositionSizing(BaseModel):
    mode: SizingMode = "fixed_pct"
    allocation_pct: Decimal = Field(default=Decimal("25"), gt=Decimal("0"), le=Decimal("100"))
    risk_pct_per_trade: Decimal = Field(default=Decimal("1"), gt=Decimal("0"), le=Decimal("25"))
    atr_period: int = Field(default=14, ge=1, le=200)
    atr_multiplier: Decimal = Field(default=Decimal("2.0"), gt=Decimal("0"), le=Decimal("20"))
    fixed_units: Decimal = Field(default=Decimal("1"), gt=Decimal("0"), le=Decimal("1000000"))


class VisualStrategySpec(BaseModel):
    name: str = Field(default="VisualStrategy", min_length=2, max_length=64)
    universe: list[str] = Field(default_factory=lambda: ["BTCUSDT"], min_length=1, max_length=20)
    timeframe: Literal["1m", "5m", "15m", "1h", "4h", "1d"] = "1h"
    indicators: list[VisualIndicator] = Field(default_factory=list, max_length=24)
    entry_rules: VisualRuleGroup
    exit_rules: VisualExitConfig = Field(default_factory=VisualExitConfig)
    position_sizing: VisualPositionSizing = Field(default_factory=VisualPositionSizing)

    @model_validator(mode="after")
    def _validate_references(self) -> VisualStrategySpec:
        cleaned_universe: list[str] = []
        for sym in self.universe:
            clean = sym.strip().upper()
            if not _SYMBOL_RE.match(clean):
                raise ValueError(f"Invalid symbol '{sym}' in universe.")
            if clean not in cleaned_universe:
                cleaned_universe.append(clean)
        self.universe = cleaned_universe

        indicator_ids: set[str] = set()
        for ind in self.indicators:
            if ind.id in indicator_ids:
                raise ValueError(f"Duplicate indicator id '{ind.id}'.")
            indicator_ids.add(ind.id)

        def _validate_group(group: VisualRuleGroup) -> None:
            for cond in group.conditions:
                _resolve_operand(cond.left, indicator_ids)
                _resolve_operand(cond.right, indicator_ids)

        _validate_group(self.entry_rules)
        if self.exit_rules.indicator_exit is not None:
            _validate_group(self.exit_rules.indicator_exit)
        return self


class VisualCompileResponse(BaseModel):
    class_name: str
    code: str
    ast_valid: bool
    markers: list[dict[str, Any]]
    warmup_bars: int
    summary: str


def _parse_decimal_literal(raw: str) -> Decimal | None:
    stripped = raw.strip()
    try:
        value = Decimal(stripped)
    except InvalidOperation:
        return None
    if not value.is_finite():
        return None
    return value


def _resolve_operand(token: str, indicator_ids: set[str]) -> tuple[str, str]:
    clean = token.strip()
    if clean in _PRICE_FIELDS:
        return ("price", clean)
    if clean in indicator_ids:
        return ("indicator", clean)
    lit = _parse_decimal_literal(clean)
    if lit is not None:
        return ("literal", str(lit))
    raise ValueError(
        f"Unknown rule operand '{token}'. Expected an indicator id, price field "
        f"({sorted(_PRICE_FIELDS)}), or finite numeric constant."
    )


def _sanitize_class_name(name: str) -> str:
    tokens = re.findall(r"[A-Za-z0-9]+", name)
    joined = "".join(tok[0].upper() + tok[1:] for tok in tokens if tok)
    if not joined:
        joined = "VisualStrategy"
    if joined[0].isdigit():
        joined = f"Strategy{joined}"
    if not joined.endswith("Strategy"):
        joined = f"{joined}Strategy"
    return joined[:64]


def _render_operand_expr(token: str, indicator_ids: set[str], slot: str) -> str:
    kind, val = _resolve_operand(token, indicator_ids)
    if kind == "price":
        return f"Decimal(str({slot}.{val}))"
    if kind == "indicator":
        key = "curr" if slot == "bar" else "prev"
        return f"{key}.get({val!r})"
    return f"Decimal({val!r})"


def _render_condition_helper(cond: VisualCondition, indicator_ids: set[str]) -> str:
    left_curr = _render_operand_expr(cond.left, indicator_ids, "bar")
    right_curr = _render_operand_expr(cond.right, indicator_ids, "bar")
    left_prev = _render_operand_expr(cond.left, indicator_ids, "prev_bar")
    right_prev = _render_operand_expr(cond.right, indicator_ids, "prev_bar")

    op_map = {
        "gt": ">",
        "gte": ">=",
        "lt": "<",
        "lte": "<=",
    }
    if cond.operator in op_map:
        sym = op_map[cond.operator]
        return f"_cmp_ok({left_curr}, {right_curr}, {sym!r})"
    if cond.operator == "cross_above":
        return (
            f"_crossed_above({left_prev}, {right_prev}, {left_curr}, {right_curr})"
        )
    return f"_crossed_below({left_prev}, {right_prev}, {left_curr}, {right_curr})"


def _render_rule_group_expr(group: VisualRuleGroup, indicator_ids: set[str]) -> str:
    parts = [
        _render_condition_helper(cond, indicator_ids)
        for cond in group.conditions
    ]
    joiner = " and " if group.combinator == "AND" else " or "
    return "(" + joiner.join(parts) + ")"


def _invert_rule_group(group: VisualRuleGroup) -> VisualRuleGroup:
    opposite_op: dict[ConditionOperator, ConditionOperator] = {
        "cross_above": "cross_below",
        "cross_below": "cross_above",
        "gt": "lt",
        "gte": "lte",
        "lt": "gt",
        "lte": "gte",
    }
    return VisualRuleGroup(
        combinator="OR" if group.combinator == "AND" else "AND",
        conditions=[
            VisualCondition(
                left=cond.left,
                operator=opposite_op[cond.operator],
                right=cond.right,
            )
            for cond in group.conditions
        ],
    )


def compile_visual_strategy(spec: VisualStrategySpec) -> VisualCompileResponse:
    """Deterministically compile a VisualStrategySpec into AST-validated QuantLoom Python."""
    class_name = _sanitize_class_name(spec.name)
    indicator_ids = {ind.id for ind in spec.indicators}
    warmup_bars = max([1, *(ind.period + 1 for ind in spec.indicators)])
    if spec.position_sizing.mode == "risk_atr":
        warmup_bars = max(warmup_bars, spec.position_sizing.atr_period + 1)

    entry_expr = _render_rule_group_expr(spec.entry_rules, indicator_ids)
    effective_exit_group = spec.exit_rules.indicator_exit
    if effective_exit_group is None and spec.exit_rules.exit_on_opposite_signal:
        effective_exit_group = _invert_rule_group(spec.entry_rules)
    exit_expr = (
        _render_rule_group_expr(effective_exit_group, indicator_ids)
        if effective_exit_group is not None
        else "False"
    )

    sl_repr = (
        repr(str(spec.exit_rules.stop_loss_pct))
        if spec.exit_rules.stop_loss_pct
        else "None"
    )
    tp_repr = (
        repr(str(spec.exit_rules.take_profit_pct))
        if spec.exit_rules.take_profit_pct
        else "None"
    )
    trail_repr = (
        repr(str(spec.exit_rules.trailing_stop_pct))
        if spec.exit_rules.trailing_stop_pct
        else "None"
    )

    indicator_defs = [
        {
            "id": ind.id,
            "kind": ind.kind,
            "period": ind.period,
            "source": ind.source,
            "std_dev": str(ind.std_dev),
        }
        for ind in spec.indicators
    ]

    lines = [
        f'"""Auto-compiled QuantLoom Visual Strategy: {class_name} ({spec.timeframe})."""',
        "",
        "from decimal import Decimal, ROUND_HALF_UP",
        "",
        "from app.backtest.strategy import BarEvent, Strategy, StrategyContext",
        "",
        "_Q8 = Decimal(\"0.00000001\")",
        "_HUNDRED = Decimal(\"100\")",
        "",
        "",
        "def _dec_sqrt(value: Decimal) -> Decimal:",
        "    if value <= Decimal(\"0\"):",
        "        return Decimal(\"0\")",
        "    return value.sqrt()",
        "",
        "",
        "def _cmp_ok(left: Decimal | None, right: Decimal | None, op: str) -> bool:",
        "    if left is None or right is None:",
        "        return False",
        "    if op == \">\":",
        "        return left > right",
        "    if op == \">=\":",
        "        return left >= right",
        "    if op == \"<\":",
        "        return left < right",
        "    return left <= right",
        "",
        "",
        "def _crossed_above(",
        "    prev_l: Decimal | None,",
        "    prev_r: Decimal | None,",
        "    curr_l: Decimal | None,",
        "    curr_r: Decimal | None,",
        ") -> bool:",
        "    if None in (prev_l, prev_r, curr_l, curr_r):",
        "        return False",
        "    return prev_l <= prev_r and curr_l > curr_r",
        "",
        "",
        "def _crossed_below(",
        "    prev_l: Decimal | None,",
        "    prev_r: Decimal | None,",
        "    curr_l: Decimal | None,",
        "    curr_r: Decimal | None,",
        ") -> bool:",
        "    if None in (prev_l, prev_r, curr_l, curr_r):",
        "        return False",
        "    return prev_l >= prev_r and curr_l < curr_r",
        "",
        "",
        "def _calc_sma(values: list[Decimal], period: int) -> Decimal | None:",
        "    if len(values) < period:",
        "        return None",
        "    window = values[-period:]",
        "    return sum(window, Decimal(\"0\")) / Decimal(period)",
        "",
        "",
        "def _calc_ema(values: list[Decimal], period: int) -> Decimal | None:",
        "    if len(values) < period:",
        "        return None",
        "    alpha = Decimal(\"2\") / Decimal(period + 1)",
        "    one_minus = Decimal(\"1\") - alpha",
        "    ema = sum(values[:period], Decimal(\"0\")) / Decimal(period)",
        "    for item in values[period:]:",
        "        ema = item * alpha + ema * one_minus",
        "    return ema",
        "",
        "",
        "def _calc_rsi(closes: list[Decimal], period: int) -> Decimal | None:",
        "    if len(closes) <= period:",
        "        return None",
        "    gains = Decimal(\"0\")",
        "    losses = Decimal(\"0\")",
        "    for idx in range(len(closes) - period, len(closes)):",
        "        delta = closes[idx] - closes[idx - 1]",
        "        if delta > Decimal(\"0\"):",
        "            gains += delta",
        "        else:",
        "            losses += abs(delta)",
        "    avg_gain = gains / Decimal(period)",
        "    avg_loss = losses / Decimal(period)",
        "    if avg_loss == Decimal(\"0\"):",
        "        return Decimal(\"100\")",
        "    rs = avg_gain / avg_loss",
        "    return Decimal(\"100\") - (Decimal(\"100\") / (Decimal(\"1\") + rs))",
        "",
        "",
        "def _calc_atr(bars: list[BarEvent], period: int) -> Decimal | None:",
        "    if len(bars) <= period:",
        "        return None",
        "    trs: list[Decimal] = []",
        "    for idx in range(len(bars) - period, len(bars)):",
        "        cur = bars[idx]",
        "        prev_close = Decimal(str(bars[idx - 1].close))",
        "        high = Decimal(str(cur.high))",
        "        low = Decimal(str(cur.low))",
        "        tr = max(high - low, abs(high - prev_close), abs(low - prev_close))",
        "        trs.append(tr)",
        "    return sum(trs, Decimal(\"0\")) / Decimal(period)",
        "",
        "",
        "def _calc_vwap(bars: list[BarEvent]) -> Decimal | None:",
        "    if not bars:",
        "        return None",
        "    pv = Decimal(\"0\")",
        "    vol_sum = Decimal(\"0\")",
        "    for item in bars:",
        "        typical = (",
        "            Decimal(str(item.high)) + Decimal(str(item.low)) + Decimal(str(item.close))",
        "        ) / Decimal(\"3\")",
        "        vol = max(Decimal(\"0\"), Decimal(str(item.volume)))",
        "        pv += typical * vol",
        "        vol_sum += vol",
        "    if vol_sum <= Decimal(\"0\"):",
        "        return Decimal(str(bars[-1].close))",
        "    return pv / vol_sum",
        "",
        "",
        "def _calc_bollinger(",
        "    values: list[Decimal], period: int, std_mult: Decimal, upper: bool",
        ") -> Decimal | None:",
        "    mean = _calc_sma(values, period)",
        "    if mean is None:",
        "        return None",
        "    window = values[-period:]",
        "    variance = sum(((v - mean) ** 2 for v in window), Decimal(\"0\")) / Decimal(period)",
        "    sigma = _dec_sqrt(variance)",
        "    return mean + std_mult * sigma if upper else mean - std_mult * sigma",
        "",
        "",
        f"class {class_name}(Strategy):",
        f"    UNIVERSE = {spec.universe!r}",
        f"    TIMEFRAME = {spec.timeframe!r}",
        f"    INDICATORS = {indicator_defs!r}",
        f"    WARMUP_BARS = {warmup_bars}",
        f"    SIZING_MODE = {spec.position_sizing.mode!r}",
        f"    ALLOCATION_PCT = Decimal({str(spec.position_sizing.allocation_pct)!r})",
        f"    RISK_PCT_PER_TRADE = Decimal({str(spec.position_sizing.risk_pct_per_trade)!r})",
        f"    ATR_PERIOD = {spec.position_sizing.atr_period}",
        f"    ATR_MULTIPLIER = Decimal({str(spec.position_sizing.atr_multiplier)!r})",
        f"    FIXED_UNITS = Decimal({str(spec.position_sizing.fixed_units)!r})",
        f"    STOP_LOSS_PCT = Decimal({sl_repr}) if {sl_repr} else None",
        f"    TAKE_PROFIT_PCT = Decimal({tp_repr}) if {tp_repr} else None",
        f"    TRAILING_STOP_PCT = Decimal({trail_repr}) if {trail_repr} else None",
        "",
        "    def initialize(self, context: StrategyContext) -> None:",
        "        self.prev_values: dict[str, Decimal | None] = {}",
        "        self.high_water_mark: Decimal | None = None",
        "",
        "    def _evaluate_indicators(self, bars: list[BarEvent]) -> dict[str, Decimal | None]:",
        "        out: dict[str, Decimal | None] = {}",
        "        opens = [Decimal(str(item.open)) for item in bars]",
        "        highs = [Decimal(str(item.high)) for item in bars]",
        "        lows = [Decimal(str(item.low)) for item in bars]",
        "        closes = [Decimal(str(item.close)) for item in bars]",
        "        for spec in self.INDICATORS:",
        "            ind_id = str(spec[\"id\"])",
        "            kind = str(spec[\"kind\"])",
        "            period = int(spec[\"period\"])",
        "            source = str(spec[\"source\"])",
        "            if source == \"open\":",
        "                series = opens",
        "            elif source == \"high\":",
        "                series = highs",
        "            elif source == \"low\":",
        "                series = lows",
        "            else:",
        "                series = closes",
        "            if kind == \"SMA\":",
        "                out[ind_id] = _calc_sma(series, period)",
        "            elif kind == \"EMA\":",
        "                out[ind_id] = _calc_ema(series, period)",
        "            elif kind == \"RSI\":",
        "                out[ind_id] = _calc_rsi(series, period)",
        "            elif kind == \"ATR\":",
        "                out[ind_id] = _calc_atr(bars, period)",
        "            elif kind == \"VWAP\":",
        "                out[ind_id] = _calc_vwap(bars)",
        "            elif kind == \"BB_UPPER\":",
        "                std_m = Decimal(str(spec[\"std_dev\"]))",
        "                out[ind_id] = _calc_bollinger(series, period, std_m, True)",
        "            elif kind == \"BB_LOWER\":",
        "                std_m = Decimal(str(spec[\"std_dev\"]))",
        "                out[ind_id] = _calc_bollinger(series, period, std_m, False)",
        "            else:",
        "                out[ind_id] = series[-1] if series else None",
        "        return out",
        "",
        "    def _compute_order_qty(self, context: StrategyContext, bar: BarEvent) -> Decimal:",
        "        price = Decimal(str(bar.close))",
        "        equity = Decimal(str(context.equity(bar.close)))",
        "        if price <= Decimal(\"0\") or equity <= Decimal(\"0\"):",
        "            return Decimal(\"0\")",
        "        if self.SIZING_MODE == \"fixed_units\":",
        "            return self.FIXED_UNITS.quantize(_Q8, rounding=ROUND_HALF_UP)",
        "        if self.SIZING_MODE == \"equal_weight\":",
        "            weight = Decimal(\"1\") / Decimal(max(1, len(self.UNIVERSE)))",
        "            return ((equity * weight) / price).quantize(_Q8, rounding=ROUND_HALF_UP)",
        "        if self.SIZING_MODE == \"risk_atr\":",
        "            atr = _calc_atr(context.history, self.ATR_PERIOD)",
        "            if atr is not None and atr > Decimal(\"0\"):",
        "                risk_budget = equity * (self.RISK_PCT_PER_TRADE / _HUNDRED)",
        "                stop_distance = atr * self.ATR_MULTIPLIER",
        "                raw_qty = risk_budget / stop_distance",
        "                max_notional_qty = (",
        "                    equity * (self.ALLOCATION_PCT / _HUNDRED)",
        "                ) / price",
        "                bounded = min(raw_qty, max_notional_qty)",
        "                return bounded.quantize(_Q8, rounding=ROUND_HALF_UP)",
        "        alloc = equity * (self.ALLOCATION_PCT / _HUNDRED)",
        "        return (alloc / price).quantize(_Q8, rounding=ROUND_HALF_UP)",
        "",
        "    def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:",
        "        bars = context.history",
        "        curr = self._evaluate_indicators(bars)",
        "        prev = self.prev_values",
        "        prev_bar = bars[-2] if len(bars) >= 2 else bar",
        "        position_qty = Decimal(str(context.position(context.symbol)))",
        "",
        "        if len(bars) < self.WARMUP_BARS:",
        "            self.prev_values = curr",
        "            return",
        "",
        f"        should_enter = {entry_expr}",
        f"        should_exit = {exit_expr}",
        "",
        "        close_price = Decimal(str(bar.close))",
        "        if position_qty > Decimal(\"0\"):",
        "            if self.high_water_mark is None or close_price > self.high_water_mark:",
        "                self.high_water_mark = close_price",
        "            trailing_hit = False",
        "            if self.TRAILING_STOP_PCT is not None and self.high_water_mark is not None:",
        "                trail_mult = Decimal(\"1\") - self.TRAILING_STOP_PCT / _HUNDRED",
        "                trail_floor = self.high_water_mark * trail_mult",
        "                trailing_hit = close_price <= trail_floor",
        "            if should_exit or trailing_hit:",
        "                self.sell(context.symbol, position_qty)",
        "                self.high_water_mark = None",
        "        elif should_enter:",
        "            qty = self._compute_order_qty(context, bar)",
        "            if qty > Decimal(\"0\"):",
        "                sl_price = (",
        "                    close_price * (Decimal(\"1\") - self.STOP_LOSS_PCT / _HUNDRED)",
        "                    if self.STOP_LOSS_PCT is not None",
        "                    else None",
        "                )",
        "                tp_price = (",
        "                    close_price * (Decimal(\"1\") + self.TAKE_PROFIT_PCT / _HUNDRED)",
        "                    if self.TAKE_PROFIT_PCT is not None",
        "                    else None",
        "                )",
        "                self.buy(context.symbol, qty, stop_loss=sl_price, take_profit=tp_price)",
        "                self.high_water_mark = close_price",
        "        else:",
        "            self.high_water_mark = None",
        "",
        "        self.prev_values = curr",
        "",
    ]

    code = "\n".join(lines)
    markers = collect_strategy_markers(code, "strategy.py")
    ast_valid = True
    try:
        validate_strategy_ast(code)
    except StrategyValidationError as exc:
        ast_valid = False
        raise ValueError(f"Generated strategy failed AST validation: {exc}") from exc

    ind_summary = ", ".join(f"{i.kind}({i.period})" for i in spec.indicators) or "price action"
    summary = (
        f"{class_name} on {', '.join(spec.universe)} ({spec.timeframe}) using {ind_summary}; "
        f"sizing={spec.position_sizing.mode}."
    )

    return VisualCompileResponse(
        class_name=class_name,
        code=code,
        ast_valid=ast_valid,
        markers=markers,
        warmup_bars=warmup_bars,
        summary=summary,
    )
