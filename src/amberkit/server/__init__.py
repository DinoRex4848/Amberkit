"""Loopback server between the core and the web UI.

HTTP for commands, a WebSocket for progress. It listens on 127.0.0.1 only and
every API call must carry the session token, so other local programs and web
pages cannot drive it.
"""
