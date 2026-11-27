"""The desktop window: a Qt WebEngine view of the loopback server.

Qt is imported only here, and only when the window is opened, so the core,
the server and the command line run without PySide6 installed.
"""
