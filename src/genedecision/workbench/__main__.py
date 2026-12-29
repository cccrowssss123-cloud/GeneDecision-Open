"""GeneDecision local workbench entry point."""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import tempfile
import webbrowser
from pathlib import Path

from . import VERSION
from .exports import restore
from .server import LocalHTTP, serve_pipes
from .store import Workspace, private_directory
from .validation import Problem


def main(argv=None):
    parser = argparse.ArgumentParser(description="GeneDecision | private local workbench")
    parser.add_argument("--version", action="version", version=f"GeneDecision {VERSION}")
    parser.add_argument("--workspace", type=Path, required=True,
                        help="New or private directory outside any code repository")
    parser.add_argument("--restore", type=Path, help="Restore trusted backup to a new workspace, then exit")
    parser.add_argument("--no-browser", action="store_true", help="Show a private local link without opening it")
    parser.add_argument("--port", type=int, default=0, help="Loopback port (default: random)")
    parser.add_argument("--stdio", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535:
        parser.error("invalid port")
    if os.name == "posix":
        os.umask(0o077)
    try:
        if args.restore:
            args.workspace.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=args.workspace.parent) as temp:
                tempfile.tempdir = temp
                restore(args.restore, args.workspace)
            print("RESTORED")
            return 0
        workspace = Workspace(args.workspace)
        tempfile.tempdir = str(private_directory(workspace.directory / ".temporary"))
        if args.stdio:
            serve_pipes(workspace)
            return 0
        with LocalHTTP(workspace, args.port) as server:
            opened = False
            if not args.no_browser:
                try:
                    opened = webbrowser.open(server.address, new=1)
                except Exception:
                    pass
            if not opened:
                print("Private one-session link. Do not share or log.", file=sys.stderr)
                print(server.address, flush=True)
            print("GeneDecision is running locally. Press Ctrl+C to stop.", file=sys.stderr)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
            return 0
    except (Problem, OSError, ValueError, sqlite3.Error) as exc:
        code = exc.code if isinstance(exc, Problem) else "WORKSPACE_OR_PORT_UNAVAILABLE"
        print(f"GeneDecision: {code}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
