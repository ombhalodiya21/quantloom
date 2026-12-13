from __future__ import annotations

import json
import sys
from typing import Any

from ..backtest.strategy import BarEvent, Strategy, StrategyContext
from ..backtest.worker import _apply_resource_limits, _format_strategy_exception, _safe_builtins
from ..market_data.base import OHLCVBar
from ..quant.decimal_utils import Q8, dec, json_num


def _compile_strategy(
    code: str, symbol: str, timeframe: str, cash: float
) -> tuple[Strategy, StrategyContext]:
    from ..backtest.sandbox import validate_strategy_ast

    tree = validate_strategy_ast(code)
    compiled = compile(tree, filename="<quantloom-strategy>", mode="exec")
    namespace: dict[str, Any] = {
        "__builtins__": _safe_builtins(),
        "__name__": "__quantloom_strategy__",
        "Strategy": Strategy,
        "StrategyContext": StrategyContext,
        "BarEvent": BarEvent,
    }
    exec(compiled, namespace, namespace)  # noqa: S102

    strategy_cls: type[Strategy] | None = None
    for val in namespace.values():
        if isinstance(val, type) and issubclass(val, Strategy) and val is not Strategy:
            strategy_cls = val

    if strategy_cls is None:
        raise ValueError("Strategy script must define a class inheriting from Strategy.")

    strategy = strategy_cls()
    context = StrategyContext(symbol=symbol, timeframe=timeframe, initial_capital=cash)
    strategy.bind_context(context)
    strategy.initialize(context)
    return strategy, context


def main() -> None:
    _apply_resource_limits()
    init_line = sys.stdin.readline()
    if not init_line:
        return

    code = ""
    try:
        init_payload = json.loads(init_line)
        code = str(init_payload["code"])
        symbol = str(init_payload["symbol"])
        timeframe = str(init_payload.get("timeframe", "1m"))
        initial_cash = json_num(dec(init_payload.get("initial_cash", "100000.0")), places=Q8)
        seed_bars = [OHLCVBar.model_validate(item) for item in init_payload.get("seed_bars", [])]

        strategy, context = _compile_strategy(code, symbol, timeframe, initial_cash)

        # Warm up indicators across seed historical bars without dispatching stale orders
        for idx, raw_bar in enumerate(seed_bars):
            bar_ev = BarEvent(
                timestamp=raw_bar.timestamp,
                open=raw_bar.open,
                high=raw_bar.high,
                low=raw_bar.low,
                close=raw_bar.close,
                volume=raw_bar.volume,
                index=idx,
            )
            context.history.append(bar_ev)
            strategy.on_bar(context, bar_ev)
        context._pending_orders.clear()
        init_logs = list(context.logs)
        context.logs.clear()

        sys.stdout.write(json.dumps({"ready": True, "logs": init_logs}) + "\n")
        sys.stdout.flush()

        next_index = len(seed_bars)
        for line in sys.stdin:
            stripped = line.strip()
            if not stripped:
                continue
            step_payload = json.loads(stripped)
            raw_bar = step_payload["bar"]
            context.cash = json_num(dec(step_payload.get("cash", context.cash)), places=Q8)
            positions = step_payload.get("positions")
            if isinstance(positions, dict):
                context.positions = {
                    str(k).upper(): json_num(dec(v), places=Q8) for k, v in positions.items()
                }

            bar_ev = BarEvent(
                timestamp=int(raw_bar["timestamp"]),
                open=json_num(dec(raw_bar["open"]), places=Q8),
                high=json_num(dec(raw_bar["high"]), places=Q8),
                low=json_num(dec(raw_bar["low"]), places=Q8),
                close=json_num(dec(raw_bar["close"]), places=Q8),
                volume=json_num(dec(raw_bar.get("volume", "0")), places=Q8),
                index=next_index,
            )
            next_index += 1
            context.history.append(bar_ev)
            strategy.on_bar(context, bar_ev)

            orders = [order.model_dump() for order in context._pending_orders]
            logs = list(context.logs)
            context._pending_orders.clear()
            context.logs.clear()

            sys.stdout.write(json.dumps({"orders": orders, "logs": logs}) + "\n")
            sys.stdout.flush()
    except Exception as exc:
        sys.stdout.write(json.dumps({"error": _format_strategy_exception(exc, code)}) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
