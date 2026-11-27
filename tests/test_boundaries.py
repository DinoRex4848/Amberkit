"""Rule 1 and rule 10, checked mechanically."""
import ast
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src" / "amberkit"
UI_MODULES = ("PySide6", "fastapi", "starlette", "uvicorn", "amberkit.server", "amberkit.shell")


def _imports(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:  # relative import inside amberkit
                parts = path.relative_to(SRC.parent).with_suffix("").parts[: -node.level]
                yield ".".join([*parts, node.module or ""]).rstrip(".")
            elif node.module:
                yield node.module


def test_core_has_no_ui_imports():
    for file in (SRC / "core").rglob("*.py"):
        for name in _imports(file):
            assert not name.startswith(UI_MODULES), f"{file.name} imports {name}"


def test_text_files_are_opened_as_utf8():
    for file in SRC.rglob("*.py"):
        text = file.read_text(encoding="utf-8")
        for call in ("read_text(", "write_text("):
            for chunk in text.split(call)[1:]:
                args = chunk.split(")")[0]
                if call == "write_text(":
                    args = chunk.split("\n")[0]
                assert "encoding=" in args, f"{file.name}: {call} without encoding"
