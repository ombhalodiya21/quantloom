"""Isolated AST-sandboxed Python execution worker for QuantLoom research notebooks."""

from __future__ import annotations

import ast
import base64
import builtins
import contextlib
import io
import json
import math
import sys
import traceback
from decimal import Decimal
from typing import Any

import numpy as np
import pandas as pd

from ..backtest.sandbox import FORBIDDEN_ATTRIBUTES, FORBIDDEN_CALLS, FORBIDDEN_IMPORT_ROOTS
from ..market_data.hub import generate_fallback_candles

NOTEBOOK_ALLOWED_IMPORTS = frozenset(
    {
        "collections",
        "dataclasses",
        "datetime",
        "decimal",
        "enum",
        "json",
        "math",
        "matplotlib",
        "matplotlib.pyplot",
        "numpy",
        "pandas",
        "statistics",
        "typing",
    }
)


class NotebookSecurityError(ValueError):
    """Raised when a notebook cell violates AST sandbox security rules."""


def validate_notebook_ast(code: str) -> ast.Module:
    """Validate notebook Python cell syntax and reject forbidden imports/calls/dunders."""
    if not code or not code.strip():
        raise NotebookSecurityError("Notebook cell cannot be empty.")
    if len(code) > 65000:
        raise NotebookSecurityError("Notebook cell exceeds 65,000 character limit.")

    try:
        tree = ast.parse(code, mode="exec")
    except SyntaxError as exc:
        lineno = exc.lineno or 1
        src_lines = code.splitlines()
        bad_line = src_lines[lineno - 1] if 1 <= lineno <= len(src_lines) else (exc.text or "")
        caret = " " * max(0, (exc.offset or 1) - 1) + "^"
        raise NotebookSecurityError(
            f"SyntaxError on line {lineno}: {exc.msg}\n  {bad_line}\n  {caret}"
        ) from exc

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root in FORBIDDEN_IMPORT_ROOTS or alias.name not in NOTEBOOK_ALLOWED_IMPORTS:
                    raise NotebookSecurityError(
                        f"Blocked import '{alias.name}': forbidden inside notebook sandbox."
                    )
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            root = mod.split(".")[0]
            if root in FORBIDDEN_IMPORT_ROOTS or mod not in NOTEBOOK_ALLOWED_IMPORTS:
                raise NotebookSecurityError(
                    f"Blocked import from '{mod}': forbidden inside notebook sandbox."
                )
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
                raise NotebookSecurityError(
                    f"Blocked call '{node.func.id}()': forbidden inside notebook sandbox."
                )
        elif isinstance(node, ast.Name) and node.id in FORBIDDEN_CALLS:
            raise NotebookSecurityError(
                f"Blocked symbol '{node.id}': forbidden inside notebook sandbox."
            )
        elif isinstance(node, ast.Attribute) and node.attr in FORBIDDEN_ATTRIBUTES:
            raise NotebookSecurityError(
                f"Blocked attribute access '.{node.attr}': forbidden inside notebook sandbox."
            )
    return tree


def _safe_import(
    name: str,
    globals_dict: dict[str, Any] | None = None,
    locals_dict: dict[str, Any] | None = None,
    fromlist: tuple[str, ...] = (),
    level: int = 0,
) -> Any:
    if name not in NOTEBOOK_ALLOWED_IMPORTS:
        raise ImportError(f"Blocked import '{name}' inside notebook sandbox.")
    if name.startswith("matplotlib"):
        import matplotlib

        matplotlib.use("Agg", force=True)
    return builtins.__import__(name, globals_dict, locals_dict, fromlist, level)


def _safe_builtins() -> dict[str, Any]:
    allowed = [
        "abs",
        "all",
        "any",
        "bool",
        "dict",
        "divmod",
        "enumerate",
        "filter",
        "float",
        "frozenset",
        "int",
        "isinstance",
        "len",
        "list",
        "map",
        "max",
        "min",
        "pow",
        "print",
        "range",
        "repr",
        "round",
        "set",
        "slice",
        "sorted",
        "str",
        "sum",
        "tuple",
        "zip",
        "Exception",
        "KeyError",
        "RuntimeError",
        "TypeError",
        "ValueError",
        "ZeroDivisionError",
        "__build_class__",
    ]
    safe: dict[str, Any] = {name: getattr(builtins, name) for name in allowed}
    safe["__import__"] = _safe_import
    return safe


def _serialize_cell_value(value: Any) -> dict[str, Any] | None:
    if isinstance(value, pd.DataFrame):
        return {
            "__ql_type__": "dataframe",
            "split": json.loads(value.to_json(orient="split", date_format="iso")),
        }
    if isinstance(value, pd.Series):
        return {
            "__ql_type__": "series",
            "name": str(value.name) if value.name is not None else None,
            "split": json.loads(value.to_json(orient="split", date_format="iso")),
        }
    if isinstance(value, np.ndarray):
        return {"__ql_type__": "ndarray", "data": value.tolist()}
    if isinstance(value, Decimal):
        return {"__ql_type__": "decimal", "value": str(value)}
    try:
        json.dumps(value)
        return {"__ql_type__": "json", "value": value}
    except (TypeError, ValueError):
        return None


def _deserialize_cell_value(payload: dict[str, Any]) -> Any:
    kind = payload.get("__ql_type__")
    if kind == "dataframe":
        split = payload["split"]
        return pd.DataFrame(split["data"], index=split["index"], columns=split["columns"])
    if kind == "series":
        split = payload["split"]
        return pd.Series(split["data"], index=split["index"], name=payload.get("name"))
    if kind == "ndarray":
        return np.array(payload["data"])
    if kind == "decimal":
        return Decimal(str(payload["value"]))
    return payload.get("value")


def _df_to_output(df: pd.DataFrame) -> dict[str, Any]:
    total_rows, total_cols = int(df.shape[0]), int(df.shape[1])
    capped = df.iloc[:100, :20].copy()
    columns = [str(col) for col in capped.columns]
    rows: list[list[Any]] = []
    for _, rec in capped.iterrows():
        row_vals: list[Any] = []
        for item in rec.tolist():
            if pd.isna(item):
                row_vals.append(None)
            elif isinstance(item, (np.integer, int)):
                row_vals.append(int(item))
            elif isinstance(item, (np.floating, float)):
                row_vals.append(round(float(item), 6))
            elif isinstance(item, (pd.Timestamp,)):
                row_vals.append(item.isoformat())
            else:
                row_vals.append(str(item))
        rows.append(row_vals)
    return {
        "output_type": "dataframe",
        "columns": columns,
        "rows": rows,
        "shape": [total_rows, total_cols],
    }


class _NotebookDataHelper:
    """Pre-injected `ql_data` helper supporting Binance, Kotak Neo, Alpaca, and Synthetic bars."""

    def __init__(self, prefetched_bars: dict[str, list[dict[str, Any]]]) -> None:
        self._prefetched = prefetched_bars

    def bars(
        self,
        symbol: str = "BTCUSDT",
        timeframe: str = "1h",
        source: str = "auto",
        limit: int = 120,
    ) -> list[dict[str, Any]]:
        clean_sym = str(symbol).strip().upper() or "BTCUSDT"
        clean_tf = str(timeframe).strip() or "1h"
        clean_src = str(source).strip().lower() or "auto"
        bounded_limit = max(5, min(int(limit), 500))
        key = f"{clean_sym}|{clean_tf}|{clean_src}|{bounded_limit}"
        if clean_src != "synthetic" and key in self._prefetched:
            return list(self._prefetched[key])
        if clean_src != "synthetic":
            for existing_key, cached in self._prefetched.items():
                if existing_key.startswith(f"{clean_sym}|{clean_tf}|"):
                    return list(cached[-bounded_limit:])
        generated = generate_fallback_candles(
            clean_sym, timeframe=clean_tf, limit=bounded_limit
        )
        return [bar.model_dump() for bar in generated]

    def ohlcv(
        self,
        symbol: str = "BTCUSDT",
        timeframe: str = "1h",
        source: str = "auto",
        limit: int = 120,
    ) -> pd.DataFrame:
        rows = self.bars(symbol=symbol, timeframe=timeframe, source=source, limit=limit)
        df = pd.DataFrame(rows)
        if not df.empty and "timestamp" in df.columns:
            df["datetime"] = pd.to_datetime(df["timestamp"], unit="s", utc=True).dt.strftime(
                "%Y-%m-%d %H:%M"
            )
            cols = ["timestamp", "datetime", "open", "high", "low", "close", "volume"]
            ordered = [col for col in cols if col in df.columns]
            df = df[ordered]
        return df

    def history(
        self,
        symbol: str = "BTCUSDT",
        timeframe: str = "1h",
        bars: int = 120,
        source: str = "auto",
    ) -> pd.DataFrame:
        """Fetch normalized historical OHLCV DataFrame for research exploration."""
        return self.ohlcv(symbol=symbol, timeframe=timeframe, source=source, limit=bars)

    def symbols(self) -> list[str]:
        """List supported QuantLoom multi-market symbols across Crypto, NSE, and US Equities."""
        return [
            "BTCUSDT",
            "ETHUSDT",
            "SOLUSDT",
            "RELIANCE.NS",
            "TCS.NS",
            "^NSEI",
            "^NSEBANK",
            "SPY",
            "AAPL",
            "NVDA",
        ]

    def fundamentals(self, symbol: str = "BTCUSDT") -> dict[str, Any]:
        """Return deterministic asset specifications & market microstructure metadata."""
        sym = str(symbol).strip().upper() or "BTCUSDT"
        if sym.endswith(".NS") or sym.startswith("^NSE"):
            return {
                "symbol": sym,
                "asset_class": "INDEX" if sym.startswith("^") else "INDIA_EQUITY",
                "exchange": "NSE",
                "currency": "INR",
                "lot_size": 25 if "NSEI" in sym else 1,
                "tick_size": 0.05,
                "sector": "Index Derivative" if sym.startswith("^") else "NIFTY 50 Equity",
                "session": "09:15-15:30 IST",
            }
        if any(tok in sym for tok in ("USDT", "USDC", "BTC", "ETH", "SOL")):
            return {
                "symbol": sym,
                "asset_class": "CRYPTO_SPOT_PERP",
                "exchange": "BINANCE",
                "currency": "USDT",
                "lot_size": 0.001,
                "tick_size": 0.01,
                "sector": "Digital Assets",
                "session": "24x7 UTC",
            }
        return {
            "symbol": sym,
            "asset_class": "US_EQUITY_ETF",
            "exchange": "NASDAQ/NYSE",
            "currency": "USD",
            "lot_size": 1,
            "tick_size": 0.01,
            "sector": "US Equities / ETF",
            "session": "09:30-16:00 EST",
        }


class _NotebookChartHelper:
    """Pre-injected `ql_chart` emitter producing Lightweight Charts JSON specs."""

    def __init__(self, outputs: list[dict[str, Any]]) -> None:
        self._outputs = outputs

    def line(
        self,
        data: pd.DataFrame | pd.Series,
        title: str = "Line Chart",
        y_cols: list[str] | None = None,
    ) -> None:
        if isinstance(data, pd.Series):
            frame = data.to_frame(name=str(data.name or "value"))
        elif isinstance(data, pd.DataFrame):
            frame = data.copy()
        else:
            raise ValueError("ql_chart.line expects a pandas DataFrame or Series.")

        if "timestamp" in frame.columns:
            ts_values = [int(v) for v in frame["timestamp"].tolist()]
        else:
            base_ts = 1_700_000_000
            ts_values = [base_ts + idx * 3600 for idx in range(len(frame))]

        if y_cols:
            cols = [c for c in y_cols if c in frame.columns]
        else:
            cols = [
                str(c)
                for c in frame.select_dtypes(include=[np.number]).columns
                if str(c) != "timestamp"
            ][:4]

        series_list: list[dict[str, Any]] = []
        for col in cols:
            points: list[dict[str, Any]] = []
            for ts, val in zip(ts_values, frame[col].tolist(), strict=False):
                if pd.isna(val):
                    continue
                points.append({"time": int(ts), "value": round(float(val), 6)})
            series_list.append({"name": col, "points": points})

        self._outputs.append(
            {
                "output_type": "chart_json",
                "chart_type": "line",
                "title": str(title),
                "series": series_list,
            }
        )

    def candles(self, df: pd.DataFrame, title: str = "Candlestick Chart") -> None:
        required = {"open", "high", "low", "close"}
        if not isinstance(df, pd.DataFrame) or not required.issubset(df.columns):
            raise ValueError("ql_chart.candles expects a DataFrame with open/high/low/close.")
        base_ts = 1_700_000_000
        candles: list[dict[str, Any]] = []
        for idx, (_, row) in enumerate(df.iterrows()):
            ts = int(row["timestamp"]) if "timestamp" in df.columns else base_ts + idx * 3600
            candles.append(
                {
                    "time": ts,
                    "open": round(float(row["open"]), 6),
                    "high": round(float(row["high"]), 6),
                    "low": round(float(row["low"]), 6),
                    "close": round(float(row["close"]), 6),
                }
            )
        self._outputs.append(
            {
                "output_type": "chart_json",
                "chart_type": "candlestick",
                "title": str(title),
                "candles": candles,
            }
        )


def _execute_cell_payload(payload: dict[str, Any]) -> dict[str, Any]:
    code = str(payload.get("code", ""))
    tree = validate_notebook_ast(code)

    outputs: list[dict[str, Any]] = []
    prefetched = payload.get("prefetched_bars") or {}

    def _ql_display(obj: Any) -> None:
        if isinstance(obj, pd.Series):
            outputs.append(_df_to_output(obj.to_frame(name=str(obj.name or "value"))))
        elif isinstance(obj, pd.DataFrame):
            outputs.append(_df_to_output(obj))
        elif obj is not None:
            outputs.append({"output_type": "text", "text": repr(obj)})

    namespace: dict[str, Any] = {
        "__builtins__": _safe_builtins(),
        "__name__": "__quantloom_notebook__",
        "np": np,
        "pd": pd,
        "math": math,
        "Decimal": Decimal,
        "ql_data": _NotebookDataHelper(prefetched),
        "ql_chart": _NotebookChartHelper(outputs),
        "ql_display": _ql_display,
    }

    saved_state = payload.get("state") or {}
    if isinstance(saved_state, dict):
        for var_name, encoded in saved_state.items():
            if isinstance(var_name, str) and isinstance(encoded, dict):
                with contextlib.suppress(Exception):
                    namespace[var_name] = _deserialize_cell_value(encoded)

    last_expr_node: ast.Expression | None = None
    if tree.body and isinstance(tree.body[-1], ast.Expr):
        last_expr_stmt = tree.body.pop()
        if isinstance(last_expr_stmt, ast.Expr):
            last_expr_node = ast.Expression(body=last_expr_stmt.value)
            ast.fix_missing_locations(last_expr_node)

    stdout_buf = io.StringIO()
    stderr_buf = io.StringIO()
    error_text: str | None = None

    with contextlib.redirect_stdout(stdout_buf), contextlib.redirect_stderr(stderr_buf):
        try:
            if tree.body:
                exec_code = compile(tree, filename="<quantloom-notebook>", mode="exec")
                exec(exec_code, namespace, namespace)  # noqa: S102
            if last_expr_node is not None:
                eval_code = compile(last_expr_node, filename="<quantloom-notebook>", mode="eval")
                result_val = eval(eval_code, namespace, namespace)  # noqa: S307
                if isinstance(result_val, pd.Series):
                    outputs.append(
                        _df_to_output(result_val.to_frame(name=str(result_val.name or "value")))
                    )
                elif isinstance(result_val, pd.DataFrame):
                    outputs.append(_df_to_output(result_val))
                elif result_val is not None:
                    outputs.append({"output_type": "text", "text": repr(result_val)})
        except Exception:
            error_text = traceback.format_exc()

    if "matplotlib" in sys.modules:
        with contextlib.suppress(Exception):
            import matplotlib.pyplot as plt

            for fig_num in plt.get_fignums():
                fig = plt.figure(fig_num)
                png_buf = io.BytesIO()
                fig.savefig(png_buf, format="png", bbox_inches="tight", dpi=130)
                b64 = base64.b64encode(png_buf.getvalue()).decode("ascii")
                outputs.append({"output_type": "image_png", "data": b64})
            plt.close("all")

    reserved = {
        "__builtins__",
        "__name__",
        "np",
        "pd",
        "math",
        "Decimal",
        "ql_data",
        "ql_chart",
        "ql_display",
    }
    next_state: dict[str, Any] = {}
    for k, v in namespace.items():
        if k in reserved or k.startswith("_"):
            continue
        encoded_val = _serialize_cell_value(v)
        if encoded_val is not None:
            next_state[k] = encoded_val

    return {
        "stdout": stdout_buf.getvalue(),
        "stderr": stderr_buf.getvalue() + (error_text or ""),
        "error": error_text,
        "outputs": outputs,
        "state": next_state,
    }


def main() -> None:
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw or "{}")
        result = _execute_cell_payload(payload)
        sys.stdout.write(json.dumps(result))
    except NotebookSecurityError as exc:
        sys.stdout.write(json.dumps({"security_error": str(exc)}))
    except Exception as exc:
        sys.stdout.write(json.dumps({"error": f"{type(exc).__name__}: {exc}"}))


if __name__ == "__main__":
    main()
