"""`zigwheel new`: write a minimal, working project."""

from __future__ import annotations

import re
from pathlib import Path

from . import _templates as t


def new_project(path: str | Path, zig: str = "system") -> Path:
    root = Path(path).resolve()
    if root.exists() and any(root.iterdir()):
        raise SystemExit(f"{root} already exists and is not empty")
    name = root.name
    pkg = re.sub(r"\W+", "_", name).strip("_").lower()
    if not pkg or pkg[0].isdigit():
        raise SystemExit(f"cannot derive a valid Python package name from {name!r}")
    files = {
        "pyproject.toml": t.PYPROJECT.format(
            name=name, pkg=pkg, extra="[pypi]" if zig == "pypi" else "", zig=zig
        ),
        "zig/root.zig": t.ROOT_ZIG.format(),
        f"python/{pkg}/__init__.py": t.INIT_PY.format(name=name),
        f"tests/test_{pkg}.py": t.TEST_PY.format(pkg=pkg),
        ".gitignore": t.GITIGNORE.format(pkg=pkg),
        "README.md": f"# {name}\n\nPython bindings written in Zig, built with zigwheel.\n\n"
        "```\nuv sync\nuv run pytest\n```\n",
    }
    for rel, text in files.items():
        f = root / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    return root
