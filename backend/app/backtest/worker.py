import builtins
import json
import sys
import traceback
from typing import Any, cast

from ..market_data.base import OHLCVBar
from .engine import run_event_driven_backtest
from .framework import ModularAlgorithm
from .margin import MarginMode
from .sandbox import ALLOWED_IMPORT_MODULES, StrategyValidationError, validate_strategy_ast
from .strategy import BarEvent, Strategy, StrategyContext


def _apply_resource_limits() -> None:
    try:
        import resource
    except ImportError:
        return
    setrlimit = getattr(resource, "setrlimit", None)
    if not callable(setrlimit):
        return
    if hasattr(resource, "RLIMIT_CPU"):
        setrlimit(resource.RLIMIT_CPU, (8, 8))
    if hasattr(resource, "RLIMIT_AS"):
        limit_bytes = 512 * 1024 * 1024
        setrlimit(resource.RLIMIT_AS, (limit_bytes, limit_bytes))


def _safe_import(
    name: str,
    globals_dict: dict[str, Any] | None = None,
    locals_dict: dict[str, Any] | None = None,
    fromlist: tuple[str, ...] = (),
    level: int = 0,
) -> Any:
    if name not in ALLOWED_IMPORT_MODULES:
        raise ImportError(f"Blocked import '{name}' inside strategy sandbox")
    return builtins.__import__(name, globals_dict, locals_dict, fromlist, level)


def _safe_builtins() -> dict[str, Any]:
    allowed_names = [
        "abs",
        "all",
        "any",
        "bool",
        "classmethod",
        "dict",
        "enumerate",
        "float",
        "int",
        "isinstance",
        "len",
        "list",
        "max",
        "min",
        "object",
        "pow",
        "property",
        "range",
        "round",
        "set",
        "sorted",
        "staticmethod",
        "str",
        "sum",
        "super",
        "tuple",
        "zip",
        "Exception",
        "ValueError",
        "RuntimeError",
        "__build_class__",
    ]
    safe: dict[str, Any] = {name: getattr(builtins, name) for name in allowed_names}
    safe["__import__"] = _safe_import
    return safe


def _instantiate_strategy(code: str) -> Strategy:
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
    for value in namespace.values():
        if (
            isinstance(value, type)
            and issubclass(value, Strategy)
            and value not in (Strategy, ModularAlgorithm)
        ):
            strategy_cls = value

    if strategy_cls is None:
        raise StrategyValidationError(
            "Strategy script must define a class inheriting from Strategy."
        )
    return strategy_cls()


def _format_strategy_exception(exc: Exception, code: str) -> str:
    if isinstance(exc, StrategyValidationError):
        return str(exc)

    code_lines = code.splitlines()
    frames = traceback.extract_tb(exc.__traceback__)
    strategy_frames = [frame for frame in frames if frame.filename == "<quantloom-strategy>"]
    target_frames = strategy_frames or frames[-3:]

    lines: list[str] = []
    if strategy_frames:
        last_line = strategy_frames[-1].lineno
        lines.append(f"{type(exc).__name__} on line {last_line}: {exc}")
    else:
        lines.append(f"{type(exc).__name__}: {exc}")

    lines.append("")
    lines.append("Traceback (most recent call last):")
    for frame in target_frames:
        lineno = frame.lineno or 0
        src = (
            code_lines[lineno - 1].rstrip()
            if frame.filename == "<quantloom-strategy>" and 1 <= lineno <= len(code_lines)
            else (frame.line or "").strip()
        )
        lines.append(f'  File "{frame.filename}", line {lineno}, in {frame.name}')
        if src:
            lines.append(f"    {src}")
    lines.append(f"{type(exc).__name__}: {exc}")
    return "\n".join(lines)


def main() -> None:
    _apply_resource_limits()
    code = ""
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw)
        code = str(payload["code"])
        bars = [OHLCVBar.model_validate(item) for item in payload["bars"]]
        strategy = _instantiate_strategy(code)
        raw_margin_mode = str(payload.get("margin_mode", "CASH")).strip().upper()
        valid_margins = {"CASH", "MIS_INTRADAY", "NFO_SPAN", "BINANCE_PERP"}
        safe_mode = raw_margin_mode if raw_margin_mode in valid_margins else "CASH"
        margin_mode = cast(MarginMode, safe_mode)
        result = run_event_driven_backtest(
            strategy=strategy,
            bars=bars,
            symbol=str(payload["symbol"]),
            timeframe=str(payload.get("timeframe", "1h")),
            initial_capital=str(payload.get("initial_capital", "100000.0")),
            slippage_bps=str(payload.get("slippage_bps", "5.0")),
            commission_model=str(payload.get("commission_model", "binance_spot")),
            commission_pct=str(payload.get("commission_pct", "0.1")),
            tie_breaker=str(payload.get("tie_breaker", "worst_case")),
            max_volume_participation=(
                str(payload["max_volume_participation"])
                if payload.get("max_volume_participation") is not None
                else None
            ),
            maker_fee_bps=(
                str(payload["maker_fee_bps"]) if payload.get("maker_fee_bps") is not None else None
            ),
            taker_fee_bps=(
                str(payload["taker_fee_bps"]) if payload.get("taker_fee_bps") is not None else None
            ),
            funding_rate_bps=str(payload.get("funding_rate_bps", "0.0")),
            india_segment=payload.get("india_segment"),
            base_currency=payload.get("base_currency"),
            margin_mode=margin_mode,
        )
        sys.stdout.write(json.dumps(result.model_dump()))
    except Exception as exc:
        sys.stdout.write(json.dumps({"error": _format_strategy_exception(exc, code)}))


if __name__ == "__main__":
    main()
