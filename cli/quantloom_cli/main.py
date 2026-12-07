"""QuantLoom local CLI (`ql`) powered by Typer and Rich."""

from __future__ import annotations

import difflib
import json
import time
from pathlib import Path, PurePosixPath
from typing import Annotated, Any, Literal

import httpx
import typer
from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table
from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

from .config import DEFAULT_API_URL, CliConfig, load_cli_config, save_cli_config

app = typer.Typer(
    name="ql",
    help="QuantLoom CLI — local strategy scaffolding, sync, DSR backtesting, and Greeks.",
    no_args_is_help=True,
)
projects_app = typer.Typer(
    name="projects",
    help="Inspect and manage remote QuantLoom strategy projects.",
    no_args_is_help=True,
)
app.add_typer(projects_app, name="projects")
console = Console()

SYNC_EXTENSIONS = {".py", ".json", ".md", ".txt", ".yaml", ".yml", ".toml"}
IGNORE_DIRS = {"__pycache__", ".git", ".venv", "venv", "node_modules", ".ruff_cache"}
MANIFEST_FILENAMES = (".quantloom.json", "quantloom.json")

STARTER_STRATEGY = '''"""QuantLoom Starter Momentum Strategy."""

from app.backtest.strategy import BarEvent, Strategy, StrategyContext


class StrategyImpl(Strategy):
    """Dual-EMA crossover starter with conservative position sizing."""

    def __init__(self, fast: int = 8, slow: int = 21) -> None:
        self.fast = fast
        self.slow = slow

    def _ema(self, values: list[float], period: int) -> float:
        alpha = 2.0 / (period + 1)
        ema_val = values[0]
        for price in values[1:]:
            ema_val = alpha * price + (1.0 - alpha) * ema_val
        return ema_val

    def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:
        if len(context.history) < self.slow:
            return
        closes = [b.close for b in context.history[-self.slow :]]
        fast_ema = self._ema(closes[-self.fast :], self.fast)
        slow_ema = self._ema(closes, self.slow)
        qty = context.position()
        if fast_ema > slow_ema and qty == 0:
            self.buy(context.symbol, max(0.01, (context.cash * 0.25) / max(bar.close, 1e-6)))
        elif fast_ema < slow_ema and qty > 0:
            self.sell(context.symbol, qty)
'''


def _auth_headers(cfg: CliConfig) -> dict[str, str]:
    headers: dict[str, str] = {}
    if cfg.token.strip():
        headers["Authorization"] = f"Bearer {cfg.token.strip()}"
    return headers


def _http_client(
    *,
    base_url: str,
    headers: dict[str, str] | None = None,
    timeout: float = 15.0,
) -> httpx.Client:
    """Bypass ambient HTTP_PROXY when targeting local loopback FastAPI servers."""
    is_loopback = any(host in base_url for host in ("://127.0.0.1", "://localhost", "://[::1]"))
    return httpx.Client(
        base_url=base_url,
        headers=headers or {},
        timeout=timeout,
        trust_env=not is_loopback,
    )


def _handle_http_error(resp: httpx.Response) -> None:
    if resp.status_code < 400:
        return
    try:
        detail = resp.json().get("detail", resp.text)
    except Exception:
        detail = resp.text
    console.print(f"[bold red]HTTP {resp.status_code}:[/bold red] {detail}")
    raise typer.Exit(code=1)


def _load_manifest(project_dir: Path) -> dict[str, Any]:
    for name in MANIFEST_FILENAMES:
        candidate = project_dir / name
        if candidate.exists():
            try:
                loaded = json.loads(candidate.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    return loaded
            except Exception:
                continue
    return {}


def _save_manifest(project_dir: Path, manifest: dict[str, Any]) -> None:
    payload = json.dumps(manifest, indent=2)
    for name in MANIFEST_FILENAMES:
        (project_dir / name).write_text(payload, encoding="utf-8")


def _collect_project_files(project_dir: Path) -> list[dict[str, str]]:
    files: list[dict[str, str]] = []
    for item in sorted(project_dir.rglob("*")):
        if not item.is_file():
            continue
        rel = item.relative_to(project_dir)
        if any(part in IGNORE_DIRS or part.startswith(".") for part in rel.parts):
            continue
        if item.name in MANIFEST_FILENAMES:
            continue
        if item.suffix.lower() not in SYNC_EXTENSIONS:
            continue
        content = item.read_text(encoding="utf-8")
        if item.suffix.lower() == ".py":
            try:
                compile(content, str(rel), "exec")
            except SyntaxError as exc:
                console.print(
                    f"[bold red]Local syntax error in {rel.as_posix()}:[/bold red] "
                    f"line {exc.lineno}: {exc.msg}"
                )
                raise typer.Exit(code=1) from exc
        files.append({"path": rel.as_posix(), "content": content})
    return files


def _push_project_dir(
    *,
    resolved: Path,
    name: str | None,
    project_id: str | None,
    note: str,
    url: str | None,
) -> dict[str, Any]:
    if resolved.is_dir():
        project_dir = resolved
        manifest = _load_manifest(project_dir)
        file_items = _collect_project_files(project_dir)
        if not file_items:
            console.print(f"[red]No strategy files found in:[/red] {project_dir}")
            raise typer.Exit(code=1)
        configured_entry = str(manifest.get("entrypoint") or "strategy.py")
        primary = (
            next((f for f in file_items if f["path"] == configured_entry), None)
            or next((f for f in file_items if f["path"] == "strategy.py"), None)
            or next(
                (
                    f
                    for f in file_items
                    if f["path"].endswith(".py") and "(Strategy)" in f["content"]
                ),
                None,
            )
            or next((f for f in file_items if f["path"].endswith(".py")), file_items[0])
        )
    else:
        strategy_file = resolved
        if not strategy_file.exists():
            console.print(f"[red]Strategy file not found:[/red] {strategy_file}")
            raise typer.Exit(code=1)
        project_dir = strategy_file.parent
        manifest = _load_manifest(project_dir)
        code = strategy_file.read_text(encoding="utf-8")
        try:
            compile(code, str(strategy_file), "exec")
        except SyntaxError as exc:
            console.print(f"[bold red]Local syntax error:[/bold red] line {exc.lineno}: {exc.msg}")
            raise typer.Exit(code=1) from exc
        primary = {"path": strategy_file.name, "content": code}
        file_items = [primary]

    cfg = load_cli_config()
    base_url = (url or cfg.url or DEFAULT_API_URL).rstrip("/")
    payload = {
        "project_id": project_id or manifest.get("project_id"),
        "name": name or manifest.get("name") or project_dir.name or "QuantLoom Strategy",
        "filename": primary["path"],
        "code": primary["content"],
        "files": file_items,
        "commit_note": note,
        "symbol": manifest.get("symbol", "BTCUSDT"),
        "timeframe": manifest.get("timeframe", "1h"),
        "market_preset": manifest.get("market_preset", "CRYPTO"),
    }
    with _http_client(base_url=base_url, headers=_auth_headers(cfg), timeout=20.0) as client:
        resp = client.post("/api/v1/cli/projects/push", json=payload)
        _handle_http_error(resp)
        res = resp.json()

    manifest["project_id"] = res["project_id"]
    manifest["name"] = res["name"]
    manifest["entrypoint"] = primary["path"]
    _save_manifest(project_dir, manifest)
    return res


@app.command()
def init(
    project_name: str = typer.Argument(..., help="Directory name to scaffold."),
    symbol: str = typer.Option("BTCUSDT", "--symbol", help="Default market symbol."),
    timeframe: str = typer.Option("1h", "--timeframe", help="Default bar timeframe."),
) -> None:
    """Scaffold a local QuantLoom strategy project folder."""
    target = Path(project_name).resolve()
    target.mkdir(parents=True, exist_ok=True)
    strategy_path = target / "strategy.py"
    gitignore_path = target / ".gitignore"

    if not strategy_path.exists():
        strategy_path.write_text(STARTER_STRATEGY, encoding="utf-8")

    manifest = {
        "name": target.name,
        "project_id": None,
        "symbol": symbol.upper(),
        "timeframe": timeframe,
        "market_preset": "INDIA_NSE" if symbol.upper().endswith(".NS") else "CRYPTO",
        "entrypoint": "strategy.py",
    }
    _save_manifest(target, manifest)
    gitignore_path.write_text("__pycache__/\n*.pyc\n.env\n*.db\n", encoding="utf-8")

    console.print(
        Panel.fit(
            f"[bold cyan]Initialized QuantLoom project:[/bold cyan] {target}\n"
            "• [green]strategy.py[/green]\n"
            "• [green]quantloom.json[/green]\n"
            "• [green].gitignore[/green]",
            title="ql init",
            border_style="cyan",
        )
    )


@app.command()
def login(
    url: str = typer.Option(DEFAULT_API_URL, "--url", help="QuantLoom API base URL."),
    token: str = typer.Option("", "--token", help="Existing QuantLoom API token (ql_...)."),
) -> None:
    """Authenticate against a QuantLoom backend and store credentials cleanly."""
    clean_url = url.rstrip("/")
    user_email = ""
    final_token = token.strip()

    with _http_client(base_url=clean_url, timeout=15.0) as client:
        if final_token:
            me_resp = client.get(
                "/api/v1/auth/me",
                headers={"Authorization": f"Bearer {final_token}"},
            )
            _handle_http_error(me_resp)
            user_email = str(me_resp.json().get("user", {}).get("email", ""))
        else:
            dev_resp = client.post("/api/v1/auth/dev-login", json={"issue_cli_token": True})
            _handle_http_error(dev_resp)
            payload = dev_resp.json()
            final_token = str(payload.get("cli_token") or payload.get("access_token") or "")
            user_email = str(payload.get("user", {}).get("email", "local@quantloom.dev"))

    saved_path = save_cli_config(CliConfig(url=clean_url, token=final_token, user_email=user_email))
    console.print(
        Panel.fit(
            f"[bold green]Authenticated[/bold green] as [cyan]{user_email or 'operator'}[/cyan]\n"
            f"Endpoint: {clean_url}\n"
            f"Config:   {saved_path}",
            title="ql login",
            border_style="green",
        )
    )


@projects_app.command("list")
def list_projects(
    url: Annotated[str | None, typer.Option("--url", help="Override API URL.")] = None,
) -> None:
    """List remote QuantLoom projects for the authenticated operator."""
    cfg = load_cli_config()
    base_url = (url or cfg.url or DEFAULT_API_URL).rstrip("/")
    with _http_client(base_url=base_url, headers=_auth_headers(cfg), timeout=15.0) as client:
        resp = client.get("/api/v1/cli/projects")
        _handle_http_error(resp)
        projects = resp.json()

    if not projects:
        console.print("[yellow]No remote QuantLoom projects found.[/yellow]")
        return

    table = Table(title="QuantLoom Remote Projects", box=box.ROUNDED, border_style="cyan")
    table.add_column("ID", style="dim", no_wrap=True)
    table.add_column("Name", style="bold white")
    table.add_column("Folder", style="cyan")
    table.add_column("Visibility", style="magenta")
    table.add_column("Market", style="green")
    table.add_column("Sharpe", justify="right", style="cyan")
    for proj in projects:
        sharpe = proj.get("last_sharpe")
        table.add_row(
            str(proj.get("id", "")),
            str(proj.get("name", "")),
            str(proj.get("folder") or "root"),
            str(proj.get("visibility") or "PRIVATE"),
            str(proj.get("market_preset") or "CRYPTO"),
            f"{float(sharpe):.2f}" if sharpe is not None else "n/a",
        )
    console.print(table)


@app.command()
def pull(
    strategy_id: Annotated[
        str | None, typer.Argument(help="Remote QuantLoom project ID to download.")
    ] = None,
    output_dir: Annotated[
        Path, typer.Option("--dir", help="Target directory.")
    ] = Path("."),
    url: Annotated[str | None, typer.Option("--url", help="Override API URL.")] = None,
) -> None:
    """Download multi-file strategy tree and metadata from QuantLoom backend."""
    cfg = load_cli_config()
    base_url = (url or cfg.url or DEFAULT_API_URL).rstrip("/")
    target_dir = output_dir.resolve()
    manifest = _load_manifest(target_dir)

    resolved_id = strategy_id or manifest.get("project_id")
    with Progress(
        SpinnerColumn(), TextColumn("[progress.description]{task.description}"), transient=True
    ) as prog:
        prog.add_task("Pulling project from QuantLoom...", total=None)
        with _http_client(base_url=base_url, headers=_auth_headers(cfg), timeout=20.0) as client:
            if not resolved_id:
                list_resp = client.get("/api/v1/cli/projects")
                _handle_http_error(list_resp)
                projects = list_resp.json()
                if not projects:
                    console.print("[yellow]No remote projects found to pull.[/yellow]")
                    raise typer.Exit(code=1)
                resolved_id = str(projects[0]["id"])
            resp = client.get(f"/api/v1/cli/projects/{resolved_id}/pull")
            _handle_http_error(resp)
            data = resp.json()

    target_dir.mkdir(parents=True, exist_ok=True)
    remote_files: list[dict[str, Any]] = list(data.get("files") or [])
    primary_filename = str(data.get("filename") or "strategy.py")
    if not remote_files and data.get("code") is not None:
        remote_files = [{"path": primary_filename, "content": str(data.get("code") or "")}]

    added = 0
    removed = 0
    written_files: list[Path] = []
    for item in remote_files:
        raw_rel = str(item.get("path") or "").strip().replace("\\", "/")
        rel_posix = PurePosixPath(raw_rel)
        if (
            not raw_rel
            or rel_posix.is_absolute()
            or any(part in {".", ".."} for part in rel_posix.parts)
        ):
            continue
        dest_file = (target_dir / Path(*rel_posix.parts)).resolve()
        if target_dir not in dest_file.parents and dest_file != target_dir:
            continue
        dest_file.parent.mkdir(parents=True, exist_ok=True)
        old_code = dest_file.read_text(encoding="utf-8") if dest_file.exists() else ""
        new_code = str(item.get("content") or "")
        dest_file.write_text(new_code, encoding="utf-8")
        written_files.append(dest_file)
        diff_lines = list(
            difflib.unified_diff(
                old_code.splitlines(),
                new_code.splitlines(),
                fromfile=f"local/{raw_rel}",
                tofile=f"remote/{raw_rel}",
                lineterm="",
            )
        )
        added += sum(1 for ln in diff_lines if ln.startswith("+") and not ln.startswith("+++"))
        removed += sum(1 for ln in diff_lines if ln.startswith("-") and not ln.startswith("---"))

    _save_manifest(
        target_dir,
        {
            "name": data.get("name", "QuantLoom Strategy"),
            "project_id": data.get("project_id"),
            "folder": data.get("folder", "root"),
            "visibility": data.get("visibility", "PRIVATE"),
            "market_preset": data.get("market_preset", "CRYPTO"),
            "entrypoint": primary_filename,
            "updated_at": data.get("updated_at"),
        },
    )

    console.print(
        Panel.fit(
            f"[bold cyan]Pulled:[/bold cyan] {data.get('name')} ({data.get('project_id')})\n"
            f"Files: {len(written_files)} synced into {target_dir}\n"
            f"Diff:  [green]+{added}[/green] / [red]-{removed}[/red] lines",
            title="ql pull",
            border_style="cyan",
        )
    )


@app.command()
def push(
    path: Annotated[
        Path, typer.Argument(help="Path to strategy directory or Python file.")
    ] = Path("."),
    name: Annotated[str | None, typer.Option("--name", help="Remote project name.")] = None,
    project_id: Annotated[
        str | None, typer.Option("--project-id", help="Remote project ID.")
    ] = None,
    note: Annotated[
        str, typer.Option("--note", "-m", help="Commit note stored on file versions.")
    ] = "CLI push snapshot",
    url: Annotated[str | None, typer.Option("--url", help="Override API URL.")] = None,
) -> None:
    """Validate Python syntax locally and push multi-file project code to QuantLoom."""
    res = _push_project_dir(
        resolved=path.resolve(),
        name=name,
        project_id=project_id,
        note=note,
        url=url,
    )
    pushed_count = len(res.get("files_pushed") or [res.get("filename")])
    console.print(
        Panel.fit(
            (
                f"[bold green]Pushed successfully[/bold green] "
                f"({res['bytes']} bytes, {pushed_count} files)\n"
                f"Project: [cyan]{res['name']}[/cyan] ({res['project_id']})\n"
                f"Status:  {'created' if res.get('created') else 'updated'}"
            ),
            title="ql push",
            border_style="green",
        )
    )


class _StrategyWatchHandler(FileSystemEventHandler):
    """Watchdog event handler recording modified project source paths."""

    def __init__(self, target_dir: Path) -> None:
        super().__init__()
        self.target_dir = target_dir
        self.pending_paths: list[str] = []

    def on_any_event(self, event: FileSystemEvent) -> None:
        if event.is_directory or event.event_type not in {"created", "modified", "moved"}:
            return
        src = Path(str(event.src_path)).resolve()
        try:
            rel = src.relative_to(self.target_dir)
        except ValueError:
            return
        if any(part in IGNORE_DIRS or part.startswith(".") for part in rel.parts):
            return
        if src.name in MANIFEST_FILENAMES or src.suffix.lower() not in SYNC_EXTENSIONS:
            return
        rel_str = rel.as_posix()
        if rel_str not in self.pending_paths:
            self.pending_paths.append(rel_str)


@app.command()
def watch(
    path: Annotated[Path, typer.Argument(help="Project folder to watch.")] = Path("."),
    project_id: Annotated[
        str | None, typer.Option("--project-id", help="Override remote project ID.")
    ] = None,
    url: Annotated[str | None, typer.Option("--url", help="Override API URL.")] = None,
    interval: Annotated[
        float, typer.Option("--interval", help="Debounce interval in seconds.")
    ] = 0.8,
    once: Annotated[
        bool,
        typer.Option(
            "--once",
            help="Sync initial state once with watchdog active and exit cleanly.",
        ),
    ] = False,
) -> None:
    """Watch local strategy files via watchdog and auto-push snapshots cleanly."""
    target_dir = path.resolve()
    if not target_dir.is_dir():
        console.print(f"[red]Watch target must be a directory:[/red] {target_dir}")
        raise typer.Exit(code=1)

    handler = _StrategyWatchHandler(target_dir)
    observer = Observer()
    observer.schedule(handler, str(target_dir), recursive=True)
    observer.start()
    console.print(f"[bold cyan]Watching[/bold cyan] {target_dir} via watchdog...")
    try:
        if once:
            res = _push_project_dir(
                resolved=target_dir,
                name=None,
                project_id=project_id,
                note="CLI watch sync",
                url=url,
            )
            console.print(
                f"[green]Synced[/green] {res['name']} ({len(res.get('files_pushed') or [])} files)"
            )
            return
        while True:
            time.sleep(max(0.2, interval))
            if handler.pending_paths:
                changed = list(handler.pending_paths)
                handler.pending_paths.clear()
                res = _push_project_dir(
                    resolved=target_dir,
                    name=None,
                    project_id=project_id,
                    note=f"CLI watch ({', '.join(changed[:3])})",
                    url=url,
                )
                console.print(
                    f"[green]Synced[/green] {', '.join(changed)} -> {res['project_id']}"
                )
    except KeyboardInterrupt:
        console.print("\n[yellow]Stopped file watcher.[/yellow]")
    finally:
        observer.stop()
        observer.join(timeout=2.0)


@app.command()
def backtest(
    strategy_file: Annotated[
        Path, typer.Argument(help="Local Python strategy file or project directory.")
    ] = Path("."),
    symbol: Annotated[str, typer.Option("--symbol", help="Instrument symbol.")] = "BTCUSDT",
    timeframe: Annotated[
        str, typer.Option("--timeframe", help="Bar timeframe (1m/5m/15m/1h/1d).")
    ] = "1h",
    capital: Annotated[float, typer.Option("--capital", help="Initial capital.")] = 10000.0,
    trials: Annotated[
        int, typer.Option("--trials", help="Search trials count for DSR adjustment.")
    ] = 1,
    sync: Annotated[
        bool,
        typer.Option("--sync/--no-sync", help="Auto-push manifest project before backtesting."),
    ] = True,
    url: Annotated[str | None, typer.Option("--url", help="Override API URL.")] = None,
) -> None:
    """Push linked project if present, run sandboxed backtest, and render Tear Sheet."""
    resolved = strategy_file.resolve()
    if resolved.is_dir():
        project_dir = resolved
        manifest = _load_manifest(project_dir)
        entry = str(manifest.get("entrypoint") or "strategy.py")
        target = (project_dir / entry).resolve()
    else:
        target = resolved
        project_dir = target.parent
        manifest = _load_manifest(project_dir)

    if not target.exists():
        console.print(f"[red]File not found:[/red] {target}")
        raise typer.Exit(code=1)

    linked_project_id = manifest.get("project_id")
    if sync and linked_project_id:
        push_res = _push_project_dir(
            resolved=project_dir,
            name=None,
            project_id=str(linked_project_id),
            note="CLI pre-backtest push",
            url=url,
        )
        linked_project_id = push_res.get("project_id")

    code = target.read_text(encoding="utf-8")
    cfg = load_cli_config()
    base_url = (url or cfg.url or DEFAULT_API_URL).rstrip("/")

    with Progress(
        SpinnerColumn(), TextColumn("[progress.description]{task.description}"), transient=True
    ) as prog:
        prog.add_task(f"Running {symbol} ({timeframe}) backtest...", total=None)
        with _http_client(base_url=base_url, headers=_auth_headers(cfg), timeout=60.0) as client:
            payload: dict[str, Any] = {
                "symbol": symbol,
                "timeframe": timeframe,
                "initial_capital": capital,
                "trials": trials,
                "code": code,
            }
            if linked_project_id:
                payload["project_id"] = str(linked_project_id)
            resp = client.post("/api/v1/backtest/run", json=payload)
            _handle_http_error(resp)
            data = resp.json()

    metrics = data["metrics"]
    dsr_val = metrics.get("deflated_sharpe_ratio")
    dsr_str = f"{float(dsr_val) * 100:.2f}%" if dsr_val is not None else "n/a"

    table = Table(
        title=f"QuantLoom Tear Sheet — {data['symbol']} ({data['timeframe']})",
        box=box.ROUNDED,
        border_style="blue",
    )
    table.add_column("Metric", style="bold white")
    table.add_column("Value", justify="right", style="cyan")
    table.add_row("Total Return", f"{metrics['total_return_pct']:+.2f}%")
    table.add_row("Sharpe Ratio", f"{metrics['sharpe_ratio']:.2f}")
    table.add_row("Deflated Sharpe Ratio (DSR)", f"{dsr_str} (trials={trials})")
    table.add_row("Max Drawdown", f"-{metrics['max_drawdown_pct']:.2f}%")
    table.add_row("Win Rate", f"{metrics['win_rate_pct']:.1f}%")
    table.add_row("Profit Factor", f"{metrics['profit_factor']:.2f}")
    table.add_row("Total Trades", str(metrics["total_trades"]))
    console.print(table)


@app.command()
def greeks(
    spot: float = typer.Option(..., "--spot", help="Underlying spot price."),
    strike: float = typer.Option(..., "--strike", help="Option strike price."),
    rate: float = typer.Option(0.05, "--rate", help="Continuously compounded risk-free rate."),
    vol: float = typer.Option(..., "--vol", help="Annualized volatility (e.g. 0.25 for 25%)."),
    days: float = typer.Option(30.0, "--days", help="Calendar days to expiry."),
    option_type: Literal["call", "put"] = typer.Option("call", "--type", help="Option side."),
    dividend: float = typer.Option(0.0, "--dividend", help="Continuous dividend yield."),
    url: str | None = typer.Option(None, "--url", help="Override API URL."),
) -> None:
    """Compute Black-Scholes option price and exact Greeks via QuantLoom SciPy engine."""
    cfg = load_cli_config()
    base_url = (url or cfg.url or DEFAULT_API_URL).rstrip("/")
    with _http_client(base_url=base_url, headers=_auth_headers(cfg), timeout=15.0) as client:
        resp = client.post(
            "/api/v1/quant/options/greeks",
            json={
                "spot": spot,
                "strike": strike,
                "rate": rate,
                "volatility": vol,
                "days_to_expiry": days,
                "option_type": option_type,
                "dividend_yield": dividend,
            },
        )
        _handle_http_error(resp)
        res = resp.json()

    table = Table(
        title=f"Black-Scholes Greeks — {option_type.upper()} K={strike} ({days:.0f}d)",
        box=box.ROUNDED,
        border_style="cyan",
    )
    table.add_column("Metric", style="bold white")
    table.add_column("Value", justify="right", style="cyan")
    table.add_row("Theoretical Price", f"{res['price']:.4f}")
    table.add_row("Delta", f"{res['delta']:.6f}")
    table.add_row("Gamma", f"{res['gamma']:.6f}")
    table.add_row("Vega (per 1% IV)", f"{res['vega']:.6f}")
    table.add_row("Theta (per day)", f"{res['theta']:.6f}")
    table.add_row("Rho (per 1% rate)", f"{res['rho']:.6f}")
    table.add_row(
        "Intrinsic / Time Value",
        f"{res['intrinsic_value']:.4f} / {res['time_value']:.4f}",
    )
    console.print(table)


@app.command()
def status(
    url: str | None = typer.Option(None, "--url", help="Override API URL."),
) -> None:
    """Inspect QuantLoom API health, active paper runs, brokers, and egress IPv4."""
    cfg = load_cli_config()
    base_url = (url or cfg.url or DEFAULT_API_URL).rstrip("/")
    with _http_client(base_url=base_url, headers=_auth_headers(cfg), timeout=15.0) as client:
        health = client.get("/health")
        _handle_http_error(health)
        telem = client.get("/api/v1/system/telemetry")
        _handle_http_error(telem)
        pub = client.get("/api/public/status")
        _handle_http_error(pub)

    h = health.json()
    t = telem.json()
    p = pub.json()
    table = Table(title=f"QuantLoom Status — {base_url}", box=box.ROUNDED, border_style="blue")
    table.add_column("Subsystem", style="bold white")
    table.add_column("Status", style="cyan")
    table.add_row("Engine Health", f"{h.get('status', 'ok')} (sandbox={p.get('sandbox_mode')})")
    table.add_row("Active Paper Runs", str(t.get("active_paper_runs", 0)))
    table.add_row("Outbound Public IPv4", str(t.get("outbound_ip") or "unknown"))
    for b in t.get("brokers", []):
        if b.get("connected"):
            state = "CONNECTED"
        elif b.get("configured"):
            state = "CONFIGURED"
        else:
            state = "UNSET"
        table.add_row(f"Broker: {b.get('label')}", state)
    console.print(table)


@app.command()
def kill(
    confirm: bool = typer.Option(False, "--confirm", help="Required confirmation flag."),
    reason: str = typer.Option("CLI emergency halt", "--reason", help="Audit reason."),
    url: str | None = typer.Option(None, "--url", help="Override API URL."),
) -> None:
    """Trigger the QuantLoom Emergency Kill Switch safely."""
    if not confirm:
        console.print(
            "[bold red]Aborted:[/bold red] pass [yellow]--confirm[/yellow] to engage Kill Switch."
        )
        raise typer.Exit(code=1)
    cfg = load_cli_config()
    base_url = (url or cfg.url or DEFAULT_API_URL).rstrip("/")
    with _http_client(base_url=base_url, headers=_auth_headers(cfg), timeout=15.0) as client:
        resp = client.post("/api/v1/kill-switch", json={"environment": "live", "reason": reason})
        _handle_http_error(resp)
        res = resp.json()
    console.print(
        Panel.fit(
            f"[bold red]EMERGENCY KILL SWITCH ENGAGED[/bold red]\n"
            f"{res.get('message')}",
            title="ql kill",
            border_style="red",
        )
    )
