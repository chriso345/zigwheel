"""PEP 517 / PEP 660 build backend.

Configured via ``[tool.zigwheel]`` in pyproject.toml:

    module-name   = "hello_zig._native"     # <python package>.<library stem>
    zig           = "pypi"                  # "pypi" (default) | "system" | "/path/to/zig"
    zig-source    = "zig/lib.zig"           # path to libary entry point
    python-source = "python"                # directory containing the package
    optimize      = "ReleaseFast"           # optional
    target        = "x86_64-linux-gnu.2.17" # optional: cross-compile / pin glibc
    platform-tag  = "manylinux_2_17_x86_64" # optional: wheel platform tag
    build-step    = "python"                # optional: run `zig build python` (your build.zig)
    build-args    = ["-Dfoo=bar"]           # optional: extra arguments for `zig build`

    [tool.zigwheel.modules]                 # optional: other Zig modules the binding file can import
    hello_zig = "src/root.zig"              #  -> @import("hello_zig") in lib.zig
"""

from __future__ import annotations

import base64
import hashlib
import re
import shutil
import sysconfig
import tarfile
import tempfile
import zipfile
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    import tomli as tomllib  # type: ignore

from .bind import library_suffix
from .build import build_library, build_with_zig_build

_HERE = Path(__file__).parent
_IGNORE = shutil.ignore_patterns(
    "__pycache__",
    "*.pyc",
    "*.so",
    "*.dylib",
    "*.dll",
    "_zigwheel.py",
    ".zig-cache",
    "zig-out",
    "*.egg-info",
    "dist",
    ".venv",
    ".git",
    ".pytest_cache",
)


# --------------------------------------------------------------------------- config


class Project:
    def __init__(self, root: Path):
        self.root = root
        data = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
        self.meta = data["project"]
        cfg = data.get("tool", {}).get("zigwheel", {})
        self.package_path, _, self.stem = cfg["module-name"].rpartition(".")
        self.zig_source = root / cfg.get("zig-source", "zig/lib.zig")
        self.python_source = root / cfg.get("python-source", "python")
        self.optimize = cfg.get("optimize", "ReleaseFast")
        self.modules = {n: root / path for n, path in cfg.get("modules", {}).items()}
        self.build_step = cfg.get("build-step")
        self.build_args = list(cfg.get("build-args", []))
        if self.build_step and (self.modules or "zig-source" in cfg):
            raise ValueError(
                "[tool.zigwheel]: `build-step` (zig build mode) cannot be combined "
                "with `zig-source` or `modules`; define modules in build.zig instead"
            )
        self.packages = cfg.get("packages") or [self.package_path.split(".")[0]]
        self.target = cfg.get("target")
        zig = cfg.get("zig", "pypi")
        # a relative path is relative to the project root, not the build's cwd
        if zig not in ("pypi", "system") and not Path(zig).expanduser().is_absolute():
            zig = str((root / zig).resolve())
        self.zig = zig
        self.platform_tag = cfg.get("platform-tag")

    @property
    def dist(self) -> str:
        return re.sub(r"[-_.]+", "_", self.meta["name"])

    @property
    def version(self) -> str:
        return self.meta["version"]

    def package_dir(self, base: Path) -> Path:
        return base / Path(*self.package_path.split("."))

    def build_native_into(self, package_dir: Path) -> Path:
        """Compile the Zig library and drop it, plus the runtime, into `package_dir`."""
        package_dir.mkdir(parents=True, exist_ok=True)
        out_file = package_dir / f"{self.stem}{library_suffix()}"
        if self.build_step:
            lib = build_with_zig_build(
                self.root,
                self.build_step,
                out_file,
                stem=self.stem,
                optimize=self.optimize,
                target=self.target,
                zig=self.zig,
                args=self.build_args,
            )
        else:
            lib = build_library(
                self.zig_source,
                out_file,
                optimize=self.optimize,
                target=self.target,
                cwd=self.root,
                zig=self.zig,
                modules=self.modules,
            )
        shutil.copyfile(_HERE / "bind.py", package_dir / "_zigwheel.py")
        return lib

    def metadata(self) -> str:
        m = self.meta
        lines = [
            "Metadata-Version: 2.1",
            f"Name: {m['name']}",
            f"Version: {m['version']}",
        ]
        if "description" in m:
            lines.append(f"Summary: {m['description']}")
        if "requires-python" in m:
            lines.append(f"Requires-Python: {m['requires-python']}")
        lines += [f"Requires-Dist: {d}" for d in m.get("dependencies", [])]
        return "\n".join(lines) + "\n"


def build_in_place(root: str | Path = ".") -> Path:
    p = Project(Path(root).resolve())
    return p.build_native_into(p.package_dir(p.python_source))


# --------------------------------------------------------------------------- wheel writing


def _write_wheel(
    path: Path, files: dict[str, bytes], p: Project, tag: str, purelib: bool
) -> None:
    di = f"{p.dist}-{p.version}.dist-info"
    files = dict(files)
    files[f"{di}/METADATA"] = p.metadata().encode()
    files[f"{di}/WHEEL"] = (
        f"Wheel-Version: 1.0\nGenerator: zigwheel\n"
        f"Root-Is-Purelib: {'true' if purelib else 'false'}\nTag: {tag}\n"
    ).encode()
    record = []
    for name, data in files.items():
        digest = (
            base64.urlsafe_b64encode(hashlib.sha256(data).digest())
            .rstrip(b"=")
            .decode()
        )
        record.append(f"{name},sha256={digest},{len(data)}")
    record.append(f"{di}/RECORD,,")
    files[f"{di}/RECORD"] = ("\n".join(record) + "\n").encode()
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)


def _collect(directory: Path) -> dict[str, bytes]:
    return {
        f.relative_to(directory).as_posix(): f.read_bytes()
        for f in sorted(directory.rglob("*"))
        if f.is_file()
    }


def _platform_tag(p: Project) -> str:
    plat = p.platform_tag or sysconfig.get_platform().replace("-", "_").replace(
        ".", "_"
    )
    return f"py3-none-{plat}"


# --------------------------------------------------------------------------- PEP 517 hooks


def get_requires_for_build_wheel(config_settings=None):
    return []


def get_requires_for_build_sdist(config_settings=None):
    return []


get_requires_for_build_editable = get_requires_for_build_wheel


def build_wheel(wheel_directory, config_settings=None, metadata_directory=None):
    p = Project(Path.cwd())
    tag = _platform_tag(p)
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / "stage"
        for pkg in p.packages:
            if not (p.python_source / pkg).is_dir():
                raise FileNotFoundError(
                    f"package {pkg!r} not found in {p.python_source} "
                    "(see `packages` / `module-name` in [tool.zigwheel])"
                )
            shutil.copytree(p.python_source / pkg, stage / pkg, ignore=_IGNORE)
        p.build_native_into(p.package_dir(stage))
        name = f"{p.dist}-{p.version}-{tag}.whl"
        _write_wheel(
            Path(wheel_directory) / name, _collect(stage), p, tag, purelib=False
        )
    return name


def build_editable(wheel_directory, config_settings=None, metadata_directory=None):
    """`pip install -e .`: build in place, then install a .pth pointing at python-source."""
    p = Project(Path.cwd())
    p.build_native_into(p.package_dir(p.python_source))
    name = f"{p.dist}-{p.version}-py3-none-any.whl"
    pth = {f"_{p.dist}_editable.pth": (str(p.python_source.resolve()) + "\n").encode()}
    _write_wheel(Path(wheel_directory) / name, pth, p, "py3-none-any", purelib=True)
    return name


def build_sdist(sdist_directory, config_settings=None):
    p = Project(Path.cwd())
    base = f"{p.dist}-{p.version}"
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / base
        shutil.copytree(p.root, stage, ignore=_IGNORE)
        (stage / "PKG-INFO").write_text(p.metadata(), encoding="utf-8")
        out = Path(sdist_directory) / f"{base}.tar.gz"
        with tarfile.open(out, "w:gz") as t:
            t.add(stage, arcname=base)
    return out.name
