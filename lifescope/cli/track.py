"""`lifescope track` — start the capture daemon."""

from __future__ import annotations

import click

from lifescope.app import build_tracker
from lifescope.config import get_settings
from lifescope.credentials import NoApiKeysError


@click.command(name="track")
def track() -> None:
    """Start the LifeScope tracker daemon (runs until Ctrl-C / shutdown)."""
    try:
        get_settings()  # validates config early
        tracker = build_tracker()
    except NoApiKeysError as exc:
        raise click.ClickException(str(exc)) from exc
    except ValueError as exc:
        raise click.ClickException(f"Invalid configuration: {exc}") from exc

    tracker.run()
