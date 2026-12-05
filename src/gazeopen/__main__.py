"""GazeOpen application entry point."""

from __future__ import annotations

import argparse

from gazeopen.app import run


def main()->int:
    parser=argparse.ArgumentParser(prog="gazeopen")
    parser.add_argument("--dry-run",action="store_true",help="log movement without touching the real cursor")
    parser.add_argument("--recalibrate",action="store_true")
    parser.add_argument("--debug",action="store_true")
    args=parser.parse_args()
    return run(args.dry_run,args.recalibrate,args.debug)


if __name__=="__main__":
    raise SystemExit(main())
