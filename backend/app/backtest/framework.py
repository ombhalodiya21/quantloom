"""5-Stage Modular Alpha Framework (Universe -> Alpha -> Portfolio -> Risk -> Execution)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import ROUND_DOWN, Decimal
from typing import Any, Literal

from ..quant.decimal_utils import ONE, Q6, ZERO, dec
from .strategy import BarEvent, Strategy, StrategyContext


@dataclass(frozen=True)
class AlphaInsight:
    symbol: str
    direction: Literal["UP", "DOWN", "FLAT"]
    magnitude: Decimal = Decimal("0.01")
    confidence: Decimal = Decimal("1.0")
    weight: Decimal | None = None
    duration_bars: int = 1


@dataclass(frozen=True)
class PortfolioTarget:
    symbol: str
    target_percent: Decimal | None = None
    quantity: Decimal | None = None


class UniverseSelectionModel(ABC):
    """Stage 1: Determine active tradeable symbols for the current bar."""

    @abstractmethod
    def select_universe(self, context: StrategyContext, bar: BarEvent) -> list[str]:
        """Return uppercase symbols selected for evaluation."""


class AlphaModel(ABC):
    """Stage 2: Emit directional AlphaInsights without mutating portfolio positions."""

    @abstractmethod
    def update(
        self,
        context: StrategyContext,
        bar: BarEvent,
        symbols: Sequence[str],
    ) -> list[AlphaInsight]:
        """Generate predictive insights across active universe symbols."""


class PortfolioConstructionModel(ABC):
    """Stage 3: Translate insights into target portfolio weights or quantities."""

    @abstractmethod
    def create_targets(
        self,
        context: StrategyContext,
        bar: BarEvent,
        insights: Sequence[AlphaInsight],
    ) -> list[PortfolioTarget]:
        """Convert insights into portfolio targets."""


class RiskManagementModel(ABC):
    """Stage 4: Constrain, clamp, or liquidate targets to protect portfolio equity."""

    @abstractmethod
    def manage_risk(
        self,
        context: StrategyContext,
        bar: BarEvent,
        targets: Sequence[PortfolioTarget],
    ) -> list[PortfolioTarget]:
        """Return risk-adjusted targets."""


class ExecutionModel(ABC):
    """Stage 5: Route final target deltas into explicit broker/backtest orders."""

    @abstractmethod
    def execute(
        self,
        context: StrategyContext,
        bar: BarEvent,
        targets: Sequence[PortfolioTarget],
    ) -> None:
        """Emit orders onto context for chronological t+1 execution."""


class StaticUniverseSelectionModel(UniverseSelectionModel):
    def __init__(self, symbols: Sequence[str]) -> None:
        self._symbols = [s.strip().upper() for s in symbols if s.strip()]

    def select_universe(self, context: StrategyContext, bar: BarEvent) -> list[str]:
        return list(self._symbols) if self._symbols else [context.symbol]


class EqualWeightingPortfolioConstructionModel(PortfolioConstructionModel):
    def __init__(self, allocation_pct: Decimal | float | str = Decimal("0.90")) -> None:
        self.allocation_pct = max(ZERO, min(ONE, dec(allocation_pct)))

    def create_targets(
        self,
        context: StrategyContext,
        bar: BarEvent,
        insights: Sequence[AlphaInsight],
    ) -> list[PortfolioTarget]:
        if not insights:
            return []
        longs = [ins for ins in insights if ins.direction == "UP"]
        flats = [ins for ins in insights if ins.direction in {"DOWN", "FLAT"}]
        targets: list[PortfolioTarget] = []
        if longs:
            per_weight = (self.allocation_pct / Decimal(len(longs))).quantize(Q6)
            for ins in longs:
                w = ins.weight if ins.weight is not None else per_weight
                targets.append(
                    PortfolioTarget(
                        symbol=ins.symbol.strip().upper(),
                        target_percent=min(ONE, max(ZERO, w)),
                    )
                )
        for ins in flats:
            targets.append(PortfolioTarget(symbol=ins.symbol.strip().upper(), target_percent=ZERO))
        return targets


class NullRiskManagementModel(RiskManagementModel):
    def manage_risk(
        self,
        context: StrategyContext,
        bar: BarEvent,
        targets: Sequence[PortfolioTarget],
    ) -> list[PortfolioTarget]:
        return list(targets)


class MaxDrawdownRiskManagementModel(RiskManagementModel):
    """Flattens targets to zero if portfolio drawdown from peak equity breaches limit."""

    def __init__(self, max_drawdown_pct: Decimal | float | str = Decimal("10")) -> None:
        self.max_drawdown_pct = max(Decimal("0.5"), dec(max_drawdown_pct))
        self._peak_equity: Decimal = ZERO
        self.halted: bool = False

    def manage_risk(
        self,
        context: StrategyContext,
        bar: BarEvent,
        targets: Sequence[PortfolioTarget],
    ) -> list[PortfolioTarget]:
        eq = dec(context.equity(bar.close))
        if eq > self._peak_equity:
            self._peak_equity = eq
        if self._peak_equity > ZERO:
            dd_pct = ((self._peak_equity - eq) / self._peak_equity) * Decimal("100")
            if dd_pct >= self.max_drawdown_pct:
                self.halted = True
                context.log(
                    f"RISK_HALT: drawdown {dd_pct:.2f}% >= {self.max_drawdown_pct:.2f}% limit"
                )
                return [PortfolioTarget(symbol=t.symbol, target_percent=ZERO) for t in targets]
        return list(targets)


class ImmediateExecutionModel(ExecutionModel):
    """Converts PortfolioTarget allocations into MARKET orders using Decimal sizing."""

    def __init__(self, min_delta_qty: Decimal = Decimal("0.0001")) -> None:
        self.min_delta_qty = min_delta_qty

    def execute(
        self,
        context: StrategyContext,
        bar: BarEvent,
        targets: Sequence[PortfolioTarget],
    ) -> None:
        px = dec(bar.close)
        if px <= ZERO:
            return
        eq = dec(context.equity(bar.close))
        for target in targets:
            sym = target.symbol.strip().upper()
            cur_qty = dec(context.positions.get(sym, ZERO))
            if target.quantity is not None:
                desired_qty = max(ZERO, dec(target.quantity))
            elif target.target_percent is not None:
                desired_notional = eq * max(ZERO, min(ONE, dec(target.target_percent)))
                desired_qty = (desired_notional / px).quantize(Q6, rounding=ROUND_DOWN)
            else:
                continue

            delta = desired_qty - cur_qty
            if delta >= self.min_delta_qty:
                context.queue_order(symbol=sym, side="BUY", qty=delta)
            elif -delta >= self.min_delta_qty and cur_qty > ZERO:
                sell_qty = min(cur_qty, -delta)
                context.queue_order(symbol=sym, side="SELL", qty=sell_qty)


@dataclass
class ModularStageTrace:
    universe: list[str] = field(default_factory=list)
    insights: int = 0
    targets: int = 0
    risk_targets: int = 0


class ModularAlgorithm(Strategy):
    """Strategy subclass composing Universe, Alpha, Portfolio, Risk & Execution models."""

    def __init__(
        self,
        *,
        universe_model: UniverseSelectionModel,
        alpha_model: AlphaModel,
        portfolio_model: PortfolioConstructionModel | None = None,
        risk_model: RiskManagementModel | None = None,
        execution_model: ExecutionModel | None = None,
    ) -> None:
        super().__init__()
        self.universe_model = universe_model
        self.alpha_model = alpha_model
        self.portfolio_model = portfolio_model or EqualWeightingPortfolioConstructionModel()
        self.risk_model = risk_model or NullRiskManagementModel()
        self.execution_model = execution_model or ImmediateExecutionModel()
        self.stage_traces: list[dict[str, Any]] = []

    def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:
        universe = self.universe_model.select_universe(context, bar)
        insights = self.alpha_model.update(context, bar, universe)
        raw_targets = self.portfolio_model.create_targets(context, bar, insights)
        safe_targets = self.risk_model.manage_risk(context, bar, raw_targets)
        self.execution_model.execute(context, bar, safe_targets)
        self.stage_traces.append(
            {
                "bar_index": bar.index,
                "universe": len(universe),
                "insights": len(insights),
                "raw_targets": len(raw_targets),
                "safe_targets": len(safe_targets),
            }
        )
