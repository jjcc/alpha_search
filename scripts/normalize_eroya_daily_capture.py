#!/usr/bin/env python3
from __future__ import annotations

from argparse import ArgumentParser
from pathlib import Path
import json

from alpha_research.eroya_daily import write_normalized


def main() -> None:
    parser = ArgumentParser()
    parser.add_argument("capture")
    args = parser.parse_args()
    profile = write_normalized(Path(args.capture))
    print(json.dumps(profile, sort_keys=True))


if __name__ == "__main__":
    main()
