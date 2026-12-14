import ast
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from ..market_data.base import OHLCVBar
from .strategy import BacktestResult


class StrategyValidationError(ValueError):
    """Raised when user strategy code violates AST security constraints."""


class StrategyTimeoutError(TimeoutError):
    """Raised when sandboxed strategy execution exceeds the CPU/wall timeout."""


ALLOWED_IMPORT_MODULES = {
    "math",
    "statistics",
    "decimal",
    "dataclasses",
    "typing",
    "collections",
    "enum",
    "numpy",
    "pandas",
    "app.backtest.strategy",
    "app.backtest.framework",
    "app.backtest.margin",
    "app.backtest.scheduler",
    "app.backtest",
}

FORBIDDEN_IMPORT_ROOTS = {
    "os",
    "subprocess",
    "socket",
    "sys",
    "pathlib",
    "shutil",
    "ctypes",
    "importlib",
    "builtins",
    "io",
    "http",
    "urllib",
    "requests",
    "httpx",
    "websockets",
    "multiprocessing",
    "threading",
    "signal",
    "resource",
    "pickle",
    "marshal",
    "inspect",
    "traceback",
    "linecache",
    "gc",
    "types",
    "code",
    "codeop",
}

FORBIDDEN_CALLS = {
    "open",
    "eval",
    "exec",
    "compile",
    "__import__",
    "__builtins__",
    "getattr",
    "setattr",
    "delattr",
    "globals",
    "locals",
    "vars",
    "dir",
    "input",
    "breakpoint",
}

FORBIDDEN_ATTRIBUTES = {
    "__builtins__",
    "__subclasses__",
    "__globals__",
    "__code__",
    "__closure__",
    "__import__",
    "__class__",
    "__base__",
    "__bases__",
    "__mro__",
    "mro",
    "__dict__",
    "__loader__",
    "__spec__",
    "__getattribute__",
    "__traceback__",
    "__frame__",
    "_pending_orders",
}


def _make_marker(
    node: ast.AST | None,
    severity: str,
    message: str,
    *,
    line: int = 1,
    col: int = 1,
    end_line: int | None = None,
    end_col: int | None = None,
) -> dict[str, Any]:
    start_line = getattr(node, "lineno", None) or line
    start_col = (getattr(node, "col_offset", 0) + 1) if node is not None else col
    stop_line = getattr(node, "end_lineno", None) or end_line or start_line
    raw_end_col = getattr(node, "end_col_offset", None)
    stop_col = (raw_end_col + 1) if raw_end_col is not None else (end_col or start_col + 1)
    return {
        "line": int(start_line),
        "col": int(start_col),
        "endLine": int(stop_line),
        "endCol": int(max(stop_col, start_col + 1)),
        "severity": severity,
        "message": message,
    }


def _collect_ast_security_markers(tree: ast.Module) -> list[dict[str, Any]]:
    markers: list[dict[str, Any]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root in FORBIDDEN_IMPORT_ROOTS or alias.name not in ALLOWED_IMPORT_MODULES:
                    markers.append(
                        _make_marker(
                            node,
                            "error",
                            (
                                f"Blocked import '{alias.name}': "
                                "only safe quantitative modules are allowed."
                            ),
                        )
                    )
        elif isinstance(node, ast.ImportFrom):
            module_name = node.module or ""
            root = module_name.split(".")[0]
            if root in FORBIDDEN_IMPORT_ROOTS or module_name not in ALLOWED_IMPORT_MODULES:
                markers.append(
                    _make_marker(
                        node,
                        "error",
                        f"Blocked import from '{module_name}': forbidden in strategy sandbox.",
                    )
                )
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
                markers.append(
                    _make_marker(
                        node,
                        "error",
                        f"Blocked call '{node.func.id}()': forbidden in strategy sandbox.",
                    )
                )
        elif isinstance(node, ast.Name) and node.id in FORBIDDEN_CALLS:
            markers.append(
                _make_marker(
                    node,
                    "error",
                    f"Blocked symbol '{node.id}': forbidden in strategy sandbox.",
                )
            )
        elif isinstance(node, ast.Attribute) and node.attr in FORBIDDEN_ATTRIBUTES:
            markers.append(
                _make_marker(
                    node,
                    "error",
                    f"Blocked attribute access '.{node.attr}': forbidden in strategy sandbox.",
                )
            )
    return markers


def collect_strategy_markers(code: str, path: str = "strategy.py") -> list[dict[str, Any]]:
    """Collect 1-based editor markers (errors + warnings) for strategy code."""
    if not code or not code.strip():
        return [_make_marker(None, "error", "File content cannot be empty.")]
    if len(code) > 65000:
        return [_make_marker(None, "error", "Strategy code exceeds 65,000 character limit.")]

    clean_path = path.strip().lower()
    if clean_path.endswith(".json"):
        try:
            json.loads(code)
        except json.JSONDecodeError as exc:
            return [
                _make_marker(
                    None,
                    "error",
                    f"Invalid JSON: {exc.msg}",
                    line=max(1, exc.lineno),
                    col=max(1, exc.colno),
                )
            ]
        return []

    if not clean_path.endswith(".py"):
        return []

    try:
        tree = ast.parse(code, mode="exec")
    except SyntaxError as exc:
        lineno = max(1, exc.lineno or 1)
        col = max(1, exc.offset or 1)
        end_line = getattr(exc, "end_lineno", None) or lineno
        end_col = getattr(exc, "end_offset", None) or (col + 1)
        return [
            _make_marker(
                None,
                "error",
                f"SyntaxError: {exc.msg}",
                line=lineno,
                col=col,
                end_line=end_line,
                end_col=max(end_col, col + 1),
            )
        ]

    markers = _collect_ast_security_markers(tree)

    # Helpful structural warnings for strategy entrypoints
    strategy_classes: list[ast.ClassDef] = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            base_names = {
                b.id
                if isinstance(b, ast.Name)
                else (b.attr if isinstance(b, ast.Attribute) else "")
                for b in node.bases
            }
            if "Strategy" in base_names:
                strategy_classes.append(node)
                methods = {
                    item.name for item in node.body if isinstance(item, ast.FunctionDef)
                }
                if "on_bar" not in methods:
                    markers.append(
                        _make_marker(
                            node,
                            "warning",
                            f"Strategy '{node.name}' should implement on_bar(self, context, bar).",
                        )
                    )
    if clean_path.endswith("strategy.py") and not strategy_classes:
        markers.append(
            _make_marker(
                None,
                "warning",
                "Define a class inheriting Strategy with an on_bar(self, context, bar) method.",
            )
        )
    return markers


def validate_strategy_ast(code: str) -> ast.Module:
    """Validate user strategy code via AST before sandbox execution."""
    if not code or not code.strip():
        raise StrategyValidationError("Strategy code cannot be empty.")
    if len(code) > 65000:
        raise StrategyValidationError("Strategy code exceeds 65,000 character limit.")

    try:
        tree = ast.parse(code, mode="exec")
    except SyntaxError as exc:
        lineno = exc.lineno or 1
        src_lines = code.splitlines()
        bad_line = src_lines[lineno - 1] if 1 <= lineno <= len(src_lines) else (exc.text or "")
        caret = " " * max(0, (exc.offset or 1) - 1) + "^"
        raise StrategyValidationError(
            f"SyntaxError on line {lineno}: {exc.msg}\n"
            f'  File "<quantloom-strategy>", line {lineno}\n'
            f"    {bad_line}\n"
            f"    {caret}\n"
            f"SyntaxError: {exc.msg}"
        ) from exc

    errors = [m for m in _collect_ast_security_markers(tree) if m["severity"] == "error"]
    if errors:
        raise StrategyValidationError(errors[0]["message"])

    return tree


def _build_execution_command(backend_root: Path) -> list[str]:
    from ..config import settings

    if settings.resolved_sandbox_mode == "CONTAINER":
        return [
            "docker",
            "run",
            "--rm",
            "-i",
            "--user",
            "10001:10001",
            "--network",
            "none",
            "--read-only",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges:true",
            "--pids-limit",
            "64",
            "--memory",
            "256m",
            "--cpus",
            "0.5",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=32m",
            settings.strategy_runner_image,
            "python",
            "-m",
            "app.backtest.worker",
        ]
    return [sys.executable, "-m", "app.backtest.worker"]


def run_sandboxed_backtest(
    code: str,
    bars: list[OHLCVBar],
    symbol: str,
    timeframe: str = "1h",
    initial_capital: float = 100000.0,
    slippage_bps: float = 5.0,
    commission_model: str = "binance_spot",
    commission_pct: float = 0.1,
    timeout_seconds: float = 10.0,
    tie_breaker: str = "worst_case",
    max_volume_participation: float | None = 0.05,
    maker_fee_bps: float | None = None,
    taker_fee_bps: float | None = None,
    funding_rate_bps: float = 0.0,
    india_segment: str | None = None,
    base_currency: str | None = None,
    margin_mode: str = "CASH",
) -> BacktestResult:
    """Validate AST and execute the strategy inside an isolated subprocess or container."""
    validate_strategy_ast(code)

    payload = {
        "code": code,
        "bars": [bar.model_dump() for bar in bars],
        "symbol": symbol,
        "timeframe": timeframe,
        "initial_capital": initial_capital,
        "slippage_bps": slippage_bps,
        "commission_model": commission_model,
        "commission_pct": commission_pct,
        "tie_breaker": tie_breaker,
        "max_volume_participation": max_volume_participation,
        "maker_fee_bps": maker_fee_bps,
        "taker_fee_bps": taker_fee_bps,
        "funding_rate_bps": funding_rate_bps,
        "india_segment": india_segment,
        "base_currency": base_currency,
        "margin_mode": margin_mode,
    }

    backend_root = Path(__file__).resolve().parents[2]
    safe_env = {
        "PATH": os.environ.get("PATH", ""),
        "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUNBUFFERED": "1",
    }

    cmd = _build_execution_command(backend_root)
    try:
        completed = subprocess.run(
            cmd,
            cwd=str(backend_root),
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            env=safe_env,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise StrategyTimeoutError(
            f"Backtest execution exceeded {timeout_seconds:.1f}s timeout limit."
        ) from exc

    if completed.returncode != 0:
        err_msg = (completed.stderr or completed.stdout or "Sandbox execution failed").strip()
        raise StrategyValidationError(err_msg)

    raw_output = json.loads(completed.stdout)
    if isinstance(raw_output, dict) and raw_output.get("error"):
        raise StrategyValidationError(str(raw_output["error"]))
    return BacktestResult.model_validate(raw_output)
