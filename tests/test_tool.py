import zipfile
from pathlib import Path

import zigwheel
from zigwheel import backend
from zigwheel.scaffold import new_project

HELLO = Path(__file__).parent.parent / "examples" / "hello"


def test_compile_and_call():
    native = zigwheel.compile(HELLO / "zig" / "lib.zig")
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
