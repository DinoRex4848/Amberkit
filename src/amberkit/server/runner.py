from __future__ import annotations

import socket
import threading

import uvicorn
from fastapi import FastAPI


class LoopbackServer:
    """Runs the app on 127.0.0.1 in a background thread.

    Port 0 picks a free port. The socket is bound before the thread starts, so
    ``origin`` is known immediately and the window never races the server.
    """

    def __init__(self, app: FastAPI, port: int = 0):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):  # Windows: no port sharing
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        self.sock.bind(("127.0.0.1", port))
        # Listen now: connections made before uvicorn starts wait in the backlog
        # instead of being refused.
        self.sock.listen(128)
        self.port = self.sock.getsockname()[1]
        self.origin = f"http://127.0.0.1:{self.port}"
        config = uvicorn.Config(app, log_level="warning", ws="websockets-sansio", lifespan="off")
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self._run, name="amberkit-server", daemon=True)

    def _run(self) -> None:
        self.server.run(sockets=[self.sock])

    def start(self) -> None:
        self.thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self.server.should_exit = True
        self.thread.join(timeout)
        self.sock.close()

    def serve_forever(self) -> None:
        """Run in the calling thread (browser mode); Ctrl+C stops it."""
        self.server.run(sockets=[self.sock])
