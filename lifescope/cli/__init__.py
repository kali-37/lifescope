"""LifeScope command-line interface.

``lifescope`` is a small Click group with three subcommands:

* ``lifescope setup``     — bootstrap data dir/DB and install autostart
* ``lifescope track``     — run the capture daemon
* ``lifescope overview``  — render productivity reports
* ``lifescope dashboard`` — serve the local web dashboard
"""

from __future__ import annotations

import click

from lifescope import __version__
from lifescope.cli.dashboard import dashboard
from lifescope.cli.overview import overview
from lifescope.cli.track import track
from lifescope.setup_autostart import setup


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(__version__, prog_name="lifescope")
def main() -> None:
    """LifeScope — see how you actually spend your time."""


main.add_command(setup)
main.add_command(track)
main.add_command(overview)
main.add_command(dashboard)


if __name__ == "__main__":
    main()
