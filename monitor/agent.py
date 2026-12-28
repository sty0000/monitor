from __future__ import annotations

import argparse
import warnings
from pathlib import Path

from .service import print_once, run_agent


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="GPU usage monitor with alerting")
    parser.add_argument("--config", type=Path, default=Path("config.yaml"), help="Path to YAML config file")
    parser.add_argument("--once", action="store_true", help="Collect one sample and print JSON")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    warnings.warn("monitor.agent is a compatibility entrypoint; use monitor.commands_cli for new scripts", DeprecationWarning, stacklevel=2)
    args = parse_args() if argv is None else parse_args(argv)
    if args.once:
        print_once(args.config)
        return 0
    return run_agent(args.config)


if __name__ == "__main__":
    raise SystemExit(main())
