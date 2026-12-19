import zipfile
from pathlib import Path

import zigwheel
from zigwheel import backend
from zigwheel.scaffold import new_project

HELLO = Path(__file__).parent.parent / "examples" / "hello"


def test_compile_and_call():
    native = zigwheel.compile(HELLO / "zig" / "lib.zig")
    # pyrefly: ignore[missing-attribute]
    assert native.add(2, 3) == 5
    assert {"add", "dot", "mean", "minmax"} <= set(native.functions)


def test_scaffold_builds_a_wheel(tmp_path, monkeypatch):
    root = new_project(tmp_path / "demo-pkg")
    monkeypatch.chdir(root)
    out = tmp_path / "out"
    out.mkdir()
    wheel = out / backend.build_wheel(str(out))
    names = zipfile.ZipFile(wheel).namelist()
    assert any(n.startswith("demo_pkg/_native.") for n in names)
    assert "demo_pkg/_zigwheel.py" in names
    assert wheel.name.startswith("demo_pkg-0.1.0-py3-none-")


# --------------------------------------------------------------------------- zig selection
import stat
import sys

import pytest

from zigwheel.build import ZigBuildError, resolve_zig


def _real_zig() -> Path:
    # pyrefly: ignore[missing-import]
    import ziglang

    return Path(ziglang.__file__).parent / (
        "zig.exe" if sys.platform == "win32" else "zig"
    )


def _fake_zig(dir_: Path, version: str) -> Path:
    f = dir_ / "zig"
    f.write_text(f'#!/bin/sh\n[ "$1" = version ] && echo {version}\n')
    f.chmod(f.stat().st_mode | stat.S_IEXEC)
    return f


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("ZIGWHEEL_ZIG", raising=False)


def test_system_is_default():
    import shutil

    assert resolve_zig() == [shutil.which("zig")]


def test_pypi_missing_gives_actionable_error(monkeypatch):
    monkeypatch.setitem(sys.modules, "ziglang", None)  # makes `import ziglang` fail
    with pytest.raises(ZigBuildError, match=r"zigwheel\[pypi\]"):
        resolve_zig("pypi")


def test_system_uses_path(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / _real_zig().name).symlink_to(_real_zig())
    monkeypatch.setenv("PATH", str(bin_dir))
    assert resolve_zig("system") == [str(bin_dir / _real_zig().name)]
    native = zigwheel.compile(HELLO / "zig" / "lib.zig", zig="system")
    # pyrefly: ignore[missing-attribute]
    assert native.add(1, 1) == 2


def test_system_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(ZigBuildError, match="no `zig` executable"):
        resolve_zig("system")


def test_explicit_path_and_env_override(monkeypatch):
    assert resolve_zig(str(_real_zig())) == [str(_real_zig())]
    monkeypatch.setenv("ZIGWHEEL_ZIG", str(_real_zig()))
    assert resolve_zig("pypi") == [str(_real_zig())]  # env wins over config


@pytest.mark.skipif(sys.platform == "win32", reason="uses a shell script")
def test_wrong_version_rejected(tmp_path):
    fake = _fake_zig(tmp_path, "0.16.0")
    with pytest.raises(ZigBuildError, match=r"needs Zig 0\.17\.x"):
        resolve_zig(str(fake))
    assert resolve_zig(str(_fake_zig(tmp_path, "0.17.0-dev.5+abc"))) == [
        str(tmp_path / "zig")
    ]


def test_backend_reads_zig_setting_and_resolves_relative_path(tmp_path):
    # With system
    root = new_project(tmp_path / "p", zig="system")
    text = (root / "pyproject.toml").read_text()
    assert 'zig = "system"' in text and 'requires = ["zigwheel>=' in text

    # With pypi
    (root / "pyproject.toml").write_text(
        text.replace('zig = "system"', 'zig = "bin/zig"')
    )
    assert backend.Project(root).zig == str((root / "bin" / "zig").resolve())
    assert (
        "zigwheel[pypi]"
        in (new_project(tmp_path / "q", zig="pypi") / "pyproject.toml").read_text()
    )


def test_missing_source_gives_clear_error(tmp_path):
    with pytest.raises(ZigBuildError, match="Zig source file not found"):
        zigwheel.compile(tmp_path / "nope.zig")
    with pytest.raises(ZigBuildError, match="zig-source"):
        zigwheel.build_library(tmp_path / "nope.zig", tmp_path / "out.so")


def test_inspect_accepts_file_or_project_dir(capsys, tmp_path):
    from zigwheel.__main__ import main

    for arg in (str(HELLO), str(HELLO / "zig" / "lib.zig")):
        assert main(["inspect", arg]) == 0
        assert "fn add(i64, i64) i64" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="without a pyproject.toml"):
        main(["inspect", str(tmp_path)])
    with pytest.raises(ZigBuildError, match="is a directory"):
        zigwheel.compile(HELLO / "zig")


def test_extra_modules_and_package_only_wheel(tmp_path, monkeypatch):
    """Binding file outside the library it wraps, plus stray dirs next to the package."""
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "root.zig").write_text(
        "pub fn twice(x: i32) i32 { return x * 2; }\n"
    )
    (tmp_path / "bind" / "zig").mkdir(parents=True)
    (tmp_path / "bind" / "zig" / "lib.zig").write_text(
        'const zw = @import("zigwheel");\nconst lib = @import("mylib");\n'
        "comptime { zw.register(@This()); }\n"
        "pub export fn twice(x: i32) i32 { return lib.twice(x); }\n"
    )
    (tmp_path / "bind" / "mypkg").mkdir()
    (tmp_path / "bind" / "mypkg" / "__init__.py").write_text("")
    (tmp_path / "bind" / "tests").mkdir()
    (tmp_path / "bind" / "tests" / "test_x.py").write_text("")
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "mypkg"\nversion = "1.0"\n[tool.zigwheel]\n'
        'module-name = "mypkg._native"\nzig-source = "bind/zig/lib.zig"\npython-source = "bind"\n'
        '[tool.zigwheel.modules]\nmylib = "src/root.zig"\n'
    )
    monkeypatch.chdir(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    names = zipfile.ZipFile(out / backend.build_wheel(str(out))).namelist()
    assert "mypkg/_native.so" in names or any(
        n.startswith("mypkg/_native.") for n in names
    )
    assert not any(n.startswith(("tests/", "zig/")) for n in names)  # only the package
    p = backend.Project(tmp_path)
    # pyrefly: ignore[missing-attribute]
    assert zigwheel.compile(p.zig_source, modules=p.modules).twice(21) == 42
    with pytest.raises(ZigBuildError, match="module 'ghost'"):
        zigwheel.build_library(
            p.zig_source, tmp_path / "x.so", modules={"ghost": tmp_path / "nope.zig"}
        )


# --------------------------------------------------------------------------- zig build mode
BUILD_ZIG = """const std = @import("std");
pub fn build(b: *std.Build) void {
    const target = b.standardTargetOptions(.{});
    const optimize = b.standardOptimizeOption(.{});
    const mod = b.addModule("lib", .{ .root_source_file = b.path("src/root.zig"), .target = target });
    const opts = b.addOptions();
    opts.addOption([]const u8, "greeting", "from build.zig");
    mod.addOptions("build", opts);
    __BLOCK__
}
"""
PY_BLOCK = """if (b.option([]const u8, "zigwheel", "set by zigwheel")) |zw| {
        const py = b.addLibrary(.{ .name = "_native", .linkage = .dynamic, .root_module = b.createModule(.{
            .root_source_file = b.path("bind.zig"), .target = target, .optimize = optimize,
            .imports = &.{
                .{ .name = "lib", .module = mod },
                .{ .name = "zigwheel", .module = b.createModule(.{ .root_source_file = .{ .cwd_relative = zw } }) },
            } }) });
        b.step("python", "py").dependOn(&b.addInstallArtifact(py, .{}).step);
    }"""


def _build_zig_project(root: Path, block: str = PY_BLOCK, extra_cfg: str = "") -> Path:
    (root / "src").mkdir(parents=True)
    (root / "pkg").mkdir()
    (root / "pkg" / "__init__.py").write_text("")
    (root / "build.zig").write_text(BUILD_ZIG.replace("__BLOCK__", block))
    (root / "src" / "root.zig").write_text(
        'pub const greeting = @import("build").greeting;\n'
    )
    (root / "bind.zig").write_text(
        'const zw = @import("zigwheel");\nconst lib = @import("lib");\n'
        "comptime { zw.register(@This()); }\n"
        'pub export fn greeting() [*:0]const u8 { const z = lib.greeting ++ "\\x00"; '
        "return @ptrCast(z.ptr); }\n"
    )
    (root / "pyproject.toml").write_text(
        '[project]\nname = "pkg"\nversion = "1.0"\n[tool.zigwheel]\n'
        f'module-name = "pkg._native"\npython-source = "."\nbuild-step = "python"\n'
        f'zig = "pypi"\n{extra_cfg}'
    )
    return root


def test_build_step_uses_build_zig_modules(tmp_path, monkeypatch):
    """The binding can import `@import("build")` options only build.zig can create."""
    root = _build_zig_project(tmp_path / "p")
    monkeypatch.chdir(root)
    out = tmp_path / "out"
    out.mkdir()
    names = zipfile.ZipFile(out / backend.build_wheel(str(out))).namelist()
    assert any(n.startswith("pkg/_native.") for n in names)
    assert "pkg/_zigwheel.py" in names
    assert not any(n.startswith("src/") for n in names)  # only the package
    backend.Project(root).build_native_into(tmp_path / "chk")
    # pyrefly: ignore[missing-attribute]
    assert zigwheel.load(tmp_path / "chk" / "_native").greeting() == "from build.zig"


def test_build_step_inspect_project_dir(tmp_path, capsys):
    from zigwheel.__main__ import main

    root = _build_zig_project(tmp_path / "p")
    assert main(["inspect", str(root), "--zig", "pypi"]) == 0
    assert "fn greeting() [*:0]const u8" in capsys.readouterr().out


def test_build_step_error_hints(tmp_path):
    forgot_option = _build_zig_project(tmp_path / "a", block="_ = optimize;")
    with pytest.raises(ZigBuildError, match=r"b\.option"):
        backend.Project(forgot_option).build_native_into(tmp_path / "o1")

    wrong_step = _build_zig_project(tmp_path / "b")
    (wrong_step / "pyproject.toml").write_text(
        (wrong_step / "pyproject.toml").read_text().replace('"python"', '"nope"')
    )
    with pytest.raises(ZigBuildError, match="has no step named 'nope'"):
        backend.Project(wrong_step).build_native_into(tmp_path / "o2")

    (tmp_path / "c").mkdir()
    (tmp_path / "c" / "pyproject.toml").write_text(
        '[project]\nname = "c"\nversion = "1"\n[tool.zigwheel]\n'
        'module-name = "c._native"\nbuild-step = "python"\n'
    )
    with pytest.raises(ZigBuildError, match="build.zig"):
        backend.Project(tmp_path / "c").build_native_into(tmp_path / "o3")


def test_build_step_cannot_mix_with_zig_source_or_modules(tmp_path):
    extras = ('zig-source = "bind.zig"\n', '[tool.zigwheel.modules]\nlib = "x.zig"\n')
    for i, extra in enumerate(extras):
        root = _build_zig_project(tmp_path / f"p{i}", extra_cfg=extra)
        with pytest.raises(ValueError, match="cannot be combined"):
            backend.Project(root)
