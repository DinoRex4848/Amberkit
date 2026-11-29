"""Command line entry point.

    amberkit            open the Amberkit window
    amberkit serve      run the interface in a browser instead (development)
"""
from __future__ import annotations

import argparse
import secrets
import sys

from . import __version__


def _utf8_console() -> None:
    # Windows consoles default to a legacy code page; file names are not ASCII.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def main(argv: list[str] | None = None) -> int:
    _utf8_console()
    parser = argparse.ArgumentParser(prog="amberkit", description="Amberkit media toolkit.")
    parser.add_argument("--version", action="version", version=f"Amberkit {__version__}")
    sub = parser.add_subparsers(dest="command")

    window = sub.add_parser("window", help="Open the Amberkit window (the default).")
    window.add_argument("--port", type=int, default=0, help="Loopback port. 0 picks a free one.")

    serve = sub.add_parser("serve", help="Serve the interface to a browser on this computer.")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--token", help="Session token. A random one is made if omitted.")

    args = parser.parse_args(argv)

    if args.command == "serve":
        from .server.app import create_app
        from .server.runner import LoopbackServer

        token = args.token or secrets.token_urlsafe(24)
        try:
            server = LoopbackServer(create_app(token), args.port)
        except OSError:
            print(f"Port {args.port} is already in use, perhaps by another Amberkit. "
                  "Close it, or choose another port with --port.", file=sys.stderr)
            return 1
        print(f"Amberkit {__version__} is running. Open this address in a browser:")
        print(f"  {server.origin}/?token={token}")
        print("Press Ctrl+C to stop.")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server.config.app.state.session.close()  # the queue, the preview and indexing
        return 0

    from .shell.window import run

    return run(getattr(args, "port", 0))


if __name__ == "__main__":
    sys.exit(main())
