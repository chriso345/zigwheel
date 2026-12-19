"""Compile Zig sources into a shared library, using Zig from PyPI or from the system."""

from __future__ import annotations

import functools
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .bind import NativeModule, library_suffix

HELPER = Path(__file__).with_name("zigwheel.zig")


class ZigBuildError(RuntimeError):
    pass


SUPPORTED_SERIES = "0.17"  # zigwheel.zig uses the 0.17 @typeInfo API
ENV_VAR = "ZIGWHEEL_ZIG"


def resolve_zig(spec: str | None = None) -> list[str]:
    """Return the command that runs Zig.

    ``spec`` is ``"system"`` (the default), ``"pypi"``, or a path to a zig executable.
    The ``ZIGWHEEL_ZIG`` environment variable, if set, overrides ``spec``; handy in CI.
    """
    spec = os.environ.get(ENV_VAR) or spec or "system"
    if spec == "pypi":
        try:
            # pyrefly: ignore[missing-import]
            import ziglang  # noqa: F401
        except ImportError:
            raise ZigBuildError(
                'zig = "pypi" but the `ziglang` package is not installed. Either depend on '
                "`zigwheel[pypi]` (or `ziglang==0.17.*`) in [build-system].requires, or set "
                f'`zig = "system"` under [tool.zigwheel] (or {ENV_VAR}=system).'
            ) from None
        cmd = [sys.executable, "-m", "ziglang"]
    elif spec == "system":
        exe = shutil.which("zig")
        if exe is None:
            raise ZigBuildError(
                'zig = "system" but no `zig` executable was found on PATH. '
                'Install Zig 0.17.x, or set zig = "pypi".'
            )
        cmd = [exe]
    else:
        exe_path = Path(spec).expanduser()
        if not exe_path.is_file():
            raise ZigBuildError(
                f'zig = {spec!r}: not "pypi", not "system", and not an existing file'
            )
        cmd = [str(exe_path)]
    _check_version(tuple(cmd), spec)
    return cmd


@functools.cache
def _check_version(cmd: tuple[str, ...], spec: str) -> None:
    ver = _run_version(list(cmd))
    if ver != SUPPORTED_SERIES and not ver.startswith(SUPPORTED_SERIES + "."):
        hint = (
            "Pin `ziglang==0.17.*`."
            if spec == "pypi"
            else f'Install Zig {SUPPORTED_SERIES}.x or use zig = "pypi".'
        )
        raise ZigBuildError(
            f"zigwheel needs Zig {SUPPORTED_SERIES}.x but `{' '.join(cmd)}` is {ver}. {hint}"
        )


def _run_version(cmd: list[str]) -> str:
    try:
        return subprocess.check_output(
            cmd + ["version"], text=True, stderr=subprocess.STDOUT
        ).strip()
    except (OSError, subprocess.CalledProcessError) as e:
        raise ZigBuildError(f"could not run `{' '.join(cmd)} version`: {e}") from None


def zig_version(zig: str | None = None) -> str:
    return _run_version(resolve_zig(zig))


def build_library(
    source: str | Path,
    out_file: str | Path,
    *,
    optimize: str = "ReleaseFast",
    target: str | None = None,
    extra_args: list[str] | tuple[str, ...] = (),
    cwd: str | Path | None = None,
    zig: str | None = None,
    modules: dict[str, str | Path] | None = None,
) -> Path:
    """`zig build-lib` a root .zig file into a dynamic library at `out_file`."""
    modules = {k: Path(v).resolve() for k, v in (modules or {}).items()}
    for name, path in modules.items():
        # pyrefly: ignore[missing-attribute]
        if not path.is_file():
            raise ZigBuildError(f"module {name!r}: file not found: {path}")
    source, out_file = Path(source).resolve(), Path(out_file).resolve()
    if source.is_dir():
        raise ZigBuildError(
            f"{source} is a directory; pass the root .zig file (e.g. zig/lib.zig)"
        )
    if not source.is_file():
        raise ZigBuildError(
            f"Zig source file not found: {source}\n"
            "Check `zig-source` under [tool.zigwheel] (default: zig/lib.zig)."
        )
    out_file.parent.mkdir(parents=True, exist_ok=True)
    cmd = resolve_zig(zig) + [
        "build-lib",
        "-dynamic",
        "-O",
        optimize,
        *[a for n in ["zigwheel", *modules] for a in ("--dep", n)],
        f"-Mroot={source}",
        f"-Mzigwheel={HELPER}",
        *[f"-M{n}={path}" for n, path in modules.items()],
        f"-femit-bin={out_file}",
        *(["-target", target] if target else []),
        *extra_args,
    ]
    proc = subprocess.run(cmd, check=False, cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise ZigBuildError(f"zig build-lib failed:\n{proc.stderr or proc.stdout}")
    for leftover in (
        out_file.with_suffix(".lib"),
        out_file.with_suffix(".pdb"),
    ):  # Windows extras
        leftover.unlink(missing_ok=True)
    return out_file


def _find_built_library(prefix: Path, stem: str) -> Path:
    suffix = library_suffix()
    for d in ("lib", "bin"):  # Windows installs DLLs to bin/
        for name in (f"lib{stem}{suffix}", f"{stem}{suffix}"):
            if (prefix / d / name).is_file():
                return prefix / d / name
    found = sorted(str(f.relative_to(prefix)) for f in prefix.rglob("*") if f.is_file())
    raise ZigBuildError(
        f"`zig build` succeeded but produced no shared library named {stem!r} "
        f"(looked for lib{stem}{suffix} / {stem}{suffix} in lib/ and bin/). "
        f"Installed files: {found or 'none'}. The library's `.name` in build.zig "
        "must match the library stem in `module-name`."
    )


def build_with_zig_build(
    root: str | Path,
    step: str,
    out_file: str | Path,
    *,
    stem: str,
    optimize: str = "ReleaseFast",
    target: str | None = None,
    zig: str | None = None,
    args: list[str] | tuple[str, ...] = (),
) -> Path:
    """Run `zig build <step>` in a project that has its own build.zig; collect the library.

    The project's build.zig must declare a `zigwheel` string option (the path to
    zigwheel.zig, passed as -Dzigwheel=...) and install a dynamic library named `stem`
    from `step`. Use this when the library needs modules only build.zig can create
    (addOptions, build.zig.zon dependencies, ...).
    """
    root, out_file = Path(root).resolve(), Path(out_file).resolve()
    if not (root / "build.zig").is_file():
        raise ZigBuildError(
            f"build-step is set but {root / 'build.zig'} does not exist"
        )
    out_file.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as prefix:
        cmd = resolve_zig(zig) + [
            "build",
            step,
            f"-Dzigwheel={HELPER}",
            f"-Doptimize={optimize}",
            *([f"-Dtarget={target}"] if target else []),
            *args,
            "--prefix",
            prefix,
        ]
        proc = subprocess.run(
            cmd, check=False, cwd=root, capture_output=True, text=True
        )
        if proc.returncode != 0:
            err = proc.stderr or proc.stdout
            hint = ""
            if 'invalid option: "zigwheel"' in err:
                hint = (
                    "\nHint: build.zig must declare the option, e.g. "
                    '`b.option([]const u8, "zigwheel", "set by zigwheel")`'
                )
            elif f"no such step: {step}" in err:
                hint = (
                    f"\nHint: build.zig has no step named {step!r}; "
                    "see `build-step` in [tool.zigwheel]."
                )
            raise ZigBuildError(f"zig build {step} failed:\n{err}{hint}")
        shutil.copyfile(_find_built_library(Path(prefix), stem), out_file)
    return out_file


def _cache_root() -> Path:
    base = os.environ.get("ZIGWHEEL_CACHE") or os.path.join(
        tempfile.gettempdir(), "zigwheel-cache"
    )
    return Path(base)


def compile(
    source: str | Path,
    *,
    optimize: str = "ReleaseFast",
    target: str | None = None,
    zig: str | None = None,
    modules: dict[str, str | Path] | None = None,
) -> NativeModule:
    """Compile (cached) and load a Zig file in one call - handy for scripts and notebooks.

    native = zigwheel.compile("fast.zig")
    native.add(1, 2)
    """
    source = Path(source).resolve()
    if source.is_dir():
        raise ZigBuildError(
            f"{source} is a directory; pass the root .zig file (e.g. zig/lib.zig)"
        )
    if not source.is_file():
        raise ZigBuildError(f"Zig source file not found: {source}")
    cmd = resolve_zig(zig)
    h = hashlib.sha256(
        f"{' '.join(cmd)}|{_run_version(cmd)}|{optimize}|{target}".encode()
    )
    for root in [
        source.parent,
        *(Path(m).resolve().parent for m in (modules or {}).values()),
    ]:
        for f in sorted(root.rglob("*.zig")):
            if ".zig-cache" not in f.parts and "zig-out" not in f.parts:
                h.update(str(f).encode())
                h.update(f.read_bytes())
    h.update(HELPER.read_bytes())
    lib = _cache_root() / h.hexdigest()[:16] / f"{source.stem}{library_suffix()}"
    if not lib.exists():
        build_library(
            source, lib, optimize=optimize, target=target, zig=zig, modules=modules
        )
    return NativeModule(lib)
