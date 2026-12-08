# zigwheel

**zigwheel** is a build backend and binding layer for writing Python extensions in Zig.

---

## Features

- PEP 517/660 build backend: works with `uv`, `pip`, and `python -m build`, including editable installs.
- Zero-boilerplate bindings: signatures are discovered from Zig via comptime reflection, so adding a function means writing only the Zig.
- Zero runtime dependencies: the small `ctypes` binding layer is vendored into your wheel, so installed packages need neither zigwheel nor Zig.
- Choose your toolchain: Zig from PyPI (`ziglang`), from your system `PATH`, or from an explicit path.
- Buffer-friendly: lists, tuples, `array.array`, and numpy arrays map to Zig pointer-and-length pairs, with zero-copy in-place mutation for writable buffers.
- Cross-compilation from one machine via Zig's `target`, with configurable wheel platform tags.
- Project scaffolding with `zigwheel new`, plus a JIT `zigwheel.compile(...)` for scripts and notebooks.
- Clear errors for the usual mistakes: wrong Zig version, missing toolchain, missing source file, mismatched buffer types.

`zigwheel` is ideal for moving hot paths out of Python without leaving a modern, dependency-light toolchain.

---

## Installation

The usual way to use zigwheel is as a build requirement (see [Usage](#usage)). To get the `zigwheel` command for scaffolding and inspection:

```bash
uvx zigwheel new myproj          # run without installing

# or install it
pip install "zigwheel[pypi]"

# Installing from source
pip install "zigwheel[pypi] @ git+https://github.com/chriso345/zigwheel"
```

The `pypi` extra pulls in the Zig toolchain from PyPI (`ziglang`).

Requires Python 3.9+ and Zig 0.17.x.

---

## Usage

A complete working project is available in the [examples/hello](examples/hello) directory.

### Quick Start

```bash
uvx zigwheel new myproj
cd myproj
uv sync
uv run pytest
```

### Project Setup

Add zigwheel as the build backend in `pyproject.toml`:

```toml
[build-system]
requires = ["zigwheel[pypi]>=0.1,<0.2"]   # plain "zigwheel" if you use zig = "system"
build-backend = "zigwheel.backend"

[project]
name = "myproj"
version = "0.1.0"

[tool.zigwheel]
module-name = "myproj._native"   # <package>.<library name>
zig = "system"                   # "system" (default) | "pypi" | "/path/to/zig"

# uv only rebuilds local projects when these files change
[tool.uv]
cache-keys = [{ file = "pyproject.toml" }, { file = "zig/**/*.zig" }]
```

### Writing Zig

Export functions with `pub export fn` and register the file once in a `comptime` block:

```zig
// zig/lib.zig
const zigwheel = @import("zigwheel");

comptime {
    // Add more files to the tuple to expose more functions.
    zigwheel.register(.{ @This(), @import("stats.zig") });
}

pub export fn add(a: i64, b: i64) i64 {
    return a +% b;
}

pub export fn dot(a: [*]const f64, a_len: usize, b: [*]const f64, b_len: usize) f64 {
    const n = @min(a_len, b_len);
    var acc: f64 = 0;
    for (a[0..n], b[0..n]) |x, y| acc += x * y;
    return acc;
}
```

### Python Package

Load the compiled library and re-export what you need:

```python
# python/myproj/__init__.py
from pathlib import Path

from ._zigwheel import load

_native = load(Path(__file__).parent / "_native")

# Every `pub export fn` becomes a module-level function.
globals().update(_native.functions)
__all__ = list(_native.functions)
```

Or import functions explicitly if you prefer IDE-friendly names:

```python
add = _native.add
dot = _native.dot
```

Then call them like any Python function:

```python
import myproj

myproj.add(2, 3)                    # 5
myproj.dot([1, 2, 3], [4, 5, 6])    # 32.0
```

### Using `build.zig`

Often libraries require a `build.zig` for additional configurations (`addOptions` modules, `build.zig.zon` dependencies, C sources). zigwheel can run a compile step in `build.zig` to build the Python extension library:

```toml
[tool.zigwheel]
module-name = "cairn._native"
python-source = "bindings/python"
build-step = "python"                # runs `zig build python`
# build-args = ["-Dsome-option=1"]   # optional extra arguments

[tool.uv]
cache-keys = [
  { file = "pyproject.toml" }, { file = "build.zig" }, { file = "build.zig.zon" },
  { file = "src/**/*.zig" },   { file = "bindings/python/zig/**/*.zig" },
]
```

Add a compile step to `build.zig`:

```zig
if (b.option([]const u8, "zigwheel", "Path to zigwheel.zig (set by zigwheel)")) |zw_path| {
    const py = b.addLibrary(.{
        .name = "_native", // must match the library name in `module-name`
        .linkage = .dynamic,
        .root_module = b.createModule(.{
            .root_source_file = b.path("bindings/python/zig/lib.zig"),
            .target = target,
            .optimize = optimize,
            .imports = &.{
                .{ .name = "cairn", .module = mod }, // your module, with its addOptions etc.
                .{ .name = "zigwheel", .module = b.createModule(.{
                    .root_source_file = .{ .cwd_relative = zw_path },
                }) },
            },
        }),
    });
    const py_step = b.step("python", "Build the Python extension library");
    py_step.dependOn(&b.addInstallArtifact(py, .{}).step);
}
```

### Commands

| Task                         | Command                                      |
| ---------------------------- | -------------------------------------------- |
| Scaffold a new project       | `zigwheel new myproj [--zig system]`         |
| Dev install / rebuild        | `uv sync` or `zigwheel develop`              |
| Build wheel and sdist        | `uv build`                                   |
| List what Python will see    | `zigwheel inspect zig/lib.zig`              |
| Show the Zig in use          | `zigwheel version [--zig system]`            |
| JIT compile in a script      | `zigwheel.compile("file.zig")`               |

`zigwheel.compile(...)` caches builds, and returns a `Native` object with the same API as a built wheel. For example, in a notebook:

```python
import zigwheel

native = zigwheel.compile("fast.zig")
native.add(1, 2)
```

---

## License

Licensed under the MIT License. See the [LICENSE](LICENSE) file for more details.
