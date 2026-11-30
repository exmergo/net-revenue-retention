"""Command-line entry point. Subcommands land with their phase issues."""

import argparse

from choam_nrr import __version__


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="choam-nrr", description=__doc__)
    parser.add_argument("--version", action="version", version=f"choam-nrr {__version__}")
    parser.parse_args(argv)
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
