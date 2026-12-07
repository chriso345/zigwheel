"""Files written by `zigwheel new`."""

PYPROJECT = """\
[build-system]
requires = ["zigwheel{extra}>=0.1,<0.2"]
build-backend = "zigwheel.backend"

[project]
name = "{name}"
version = "0.1.0"
description = "Python bindings written in Zig"
requires-python = ">=3.9"

[tool.zigwheel]
module-name = "{pkg}._native"
zig = "{zig}"                 # "pypi" | "system" | "/path/to/zig"
zig-source = "zig/root.zig"
python-source = "python"
optimize = "ReleaseFast"

# uv only rebuilds local projects when these files change; list your Zig sources.
[tool.uv]
cache-keys = [{{ file = "pyproject.toml" }}, {{ file = "zig/**/*.zig" }}]
"""

ROOT_ZIG = """\
const zigwheel = @import("zigwheel");

comptime {{
    // List every Zig file whose `pub export fn`s should be visible from Python.
    zigwheel.register(.{{@This()}});
}}

pub export fn add(a: i64, b: i64) i64 {{
    return a +% b;
}}
"""

INIT_PY = '''\
"""{name}: Python bindings written in Zig."""
from pathlib import Path

from ._zigwheel import load

_native = load(Path(__file__).parent / "_native")

# Every `pub export fn` from Zig becomes a module-level function.
globals().update(_native.functions)
__all__ = list(_native.functions)
'''

TEST_PY = """\
import {pkg}


def test_add():
    assert {pkg}.add(2, 3) == 5
"""

GITIGNORE = """\
__pycache__/
.zig-cache/
zig-out/
dist/
*.egg-info/
.venv/
python/{pkg}/_native.*
python/{pkg}/_zigwheel.py
"""
