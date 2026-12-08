"""python -m zigwheel <command>"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import compile as zig_compile
from . import zig_version


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="zigwheel", description="Build and inspect Zig extensions for Python."
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new", help="scaffold a new Zig-backed Python project")
    n.add_argument(
        "path", help="directory to create; its name becomes the project name"
    )
    n.add_argument(
        "--zig",
        choices=["pypi", "system"],
        default="system",
        help="where the new project gets Zig from (default: system)",
    )
    d = sub.add_parser("develop", help="build the Zig library in place")
    d.add_argument(
        "path", nargs="?", default=".", help="project directory (default: .)"
    )
    i = sub.add_parser(
        "inspect", help="compile a .zig file and list the functions Python will see"
    )
    i.add_argument("source")
    i.add_argument(
        "--zig", default="system", help='"pypi", "system" or a path (default: system)'
    )
    v = sub.add_parser(
        "version", help="print the Zig version and which toolchain is used"
    )
    v.add_argument(
        "--zig", default="system", help='"pypi", "system" or a path (default: system)'
    )
    args = ap.parse_args(argv)

    if args.cmd == "new":
        from .scaffold import new_project

        root = new_project(args.path, zig=args.zig)
        print(f"created {root}\nnext: cd {root} && uv sync && uv run pytest")
    elif args.cmd == "develop":
        from .backend import build_in_place

        print(f"built {build_in_place(args.path)}")
    elif args.cmd == "inspect":
        src = Path(args.source)
        if src.is_dir():
            if not (src / "pyproject.toml").is_file():
                raise SystemExit(
                    f"{src} is a directory without a pyproject.toml; "
                    "pass a .zig file or a zigwheel project directory"
                )
            from .backend import Project

            p = Project(src.resolve())
            if p.build_step:  # build.zig mode: build for real, then load the result
                import atexit
                import shutil
                import tempfile

                from .bind import load

                p.zig = args.zig or p.zig
                tmp = tempfile.mkdtemp(prefix="zigwheel-inspect-")
                atexit.register(shutil.rmtree, tmp, ignore_errors=True)
                p.build_native_into(Path(tmp))
                mod = load(Path(tmp) / p.stem)
            else:
                mod = zig_compile(
                    p.zig_source,
                    optimize=p.optimize,
                    target=p.target,
                    zig=args.zig or p.zig,
                    modules=p.modules,
                )
        else:
            mod = zig_compile(src, zig=args.zig)
        for fn in mod.functions.values():
            print(
                fn.zig_signature
                + ("" if not fn._error else f"   [unsupported: {fn._error}]")
            )
    else:
        from .build import resolve_zig

        print(f"{zig_version(args.zig)}  ({' '.join(resolve_zig(args.zig))})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
