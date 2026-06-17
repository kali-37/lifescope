"""``lifescope dashboard`` — serve the local web dashboard."""

from __future__ import annotations

import click
from rich.console import Console

from lifescope.config import get_settings
from lifescope.web.server import serve

_console = Console()


@click.command(name="dashboard")
@click.option("--host", default=None, help="Bind address (default: config WEB_HOST).")
@click.option("--port", type=int, default=None, help="Port (default: config WEB_PORT).")
@click.option("--no-browser", is_flag=True, default=False, help="Do not open a browser.")
def dashboard(host: str | None, port: int | None, no_browser: bool) -> None:
    """Serve the LifeScope web dashboard (Ctrl-C to stop)."""
    from dataclasses import replace

    settings = get_settings()
    if host is not None:
        settings = replace(settings, web_host=host)
    if port is not None:
        settings = replace(settings, web_port=port)

    url = f"http://{settings.web_host}:{settings.web_port}/"
    _console.print(f"[bold green]LifeScope dashboard[/] → [link={url}]{url}[/link]")
    _console.print("[dim]Press Ctrl-C to stop.[/]")
    serve(settings, open_browser=not no_browser)
