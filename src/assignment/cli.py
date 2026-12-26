"""Command line: `assign CONFIG EXPERIMENT USER [attribute=value ...]`."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict

from .engine import Engine


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="assign", description="Explain one assignment decision.")
    parser.add_argument("config")
    parser.add_argument("experiment")
    parser.add_argument("unit_id")
    parser.add_argument("attributes", nargs="*", help="for example country=US")
    args = parser.parse_args(argv)
    if any("=" not in item for item in args.attributes):
        parser.error("attributes must look like name=value")
    attributes = dict(item.split("=", 1) for item in args.attributes)
    engine = Engine.load(args.config)
    if args.experiment not in engine.experiments:
        parser.error(f"unknown experiment {args.experiment!r}")
    print(json.dumps(asdict(engine.assign(args.experiment, args.unit_id, attributes)), indent=2))
