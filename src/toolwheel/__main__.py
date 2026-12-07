"""Entry point. Headless flags never import GTK, so ``--run`` works over SSH and in CI."""

from __future__ import annotations

import sys


def main() -> int:
    argv = sys.argv[1:]
    from .cli import wants_headless

    if wants_headless(argv):
        from .cli import main as cli_main

        return cli_main(argv)
    from .ui.app import run

    return run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
