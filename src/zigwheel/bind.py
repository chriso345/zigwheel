"""zigwheel runtime: load a Zig shared library and expose its exports as Python functions.

Pure standard library (ctypes). This single file is vendored into built wheels as
``<package>/_zigwheel.py`` so installed packages have no runtime dependencies.
"""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path
from typing import Any

__all__ = ["NativeModule", "ZigFunction", "library_suffix", "load"]

# --------------------------------------------------------------------------- types

_C = ctypes
_SCALARS: dict[str, tuple[Any, Any]] = {
    # zig type      (ctypes type,  python annotation)
    "i8": (_C.c_int8, int),
    "i16": (_C.c_int16, int),
    "i32": (_C.c_int32, int),
    "i64": (_C.c_int64, int),
    "u8": (_C.c_uint8, int),
    "u16": (_C.c_uint16, int),
    "u32": (_C.c_uint32, int),
    "u64": (_C.c_uint64, int),
    "isize": (_C.c_ssize_t, int),
    "usize": (_C.c_size_t, int),
    "f32": (_C.c_float, float),
    "f64": (_C.c_double, float),
    "bool": (_C.c_bool, bool),
    "c_short": (_C.c_short, int),
    "c_ushort": (_C.c_ushort, int),
    "c_int": (_C.c_int, int),
    "c_uint": (_C.c_uint, int),
    "c_long": (_C.c_long, int),
    "c_ulong": (_C.c_ulong, int),
    "c_longlong": (_C.c_longlong, int),
    "c_ulonglong": (_C.c_ulonglong, int),
}
_FLOATS = (_C.c_float, _C.c_double)


def _is_signed(ct: Any) -> bool:
    return ct(-1).value == -1 if ct is not _C.c_bool else False


def library_suffix() -> str:
    if sys.platform == "win32":
        return ".dll"  # pyrefly: ignore[inactive-code]
    if sys.platform == "darwin":
        return ".dylib"  # pyrefly: ignore[inactive-code]
    return ".so"  # pyrefly: ignore[inactive-code]


def _parse_scalar(name: str):
    return _SCALARS.get(name.strip())


class _Param:
    """One *Python-level* argument, possibly spanning several C parameters."""

    # kinds: scalar | cstr | slice | ref | opaque
    def __init__(
        self,
        kind: str,
        ctypes_args: list,
        ct: Any = None,
        *,
        const=True,
        optional=False,
        annotation=Any,
    ):
        self.kind, self.ctypes_args, self.ct = kind, ctypes_args, ct
        self.const, self.optional, self.annotation = const, optional, annotation


def _strip_optional(t: str) -> tuple[str, bool]:
    t = t.strip()
    return (t[1:], True) if t.startswith("?") else (t, False)


def _parse_param(t: str, next_t: str | None) -> tuple[_Param, int]:
    """Return (param, number_of_C_params_consumed). Raises TypeError if unsupported."""
    t, optional = _strip_optional(t)
    if (sc := _parse_scalar(t)) is not None:
        return _Param("scalar", [sc[0]], sc[0], annotation=sc[1]), 1
    if t == "[*:0]const u8":
        return _Param("cstr", [_C.c_char_p], optional=optional, annotation=str), 1
    if t in ("*anyopaque", "*const anyopaque", "[*]anyopaque", "[*]const anyopaque"):
        return _Param("opaque", [_C.c_void_p], optional=optional, annotation=Any), 1
    for prefix, many in (
        ("[*]const ", True),
        ("[*]", True),
        ("*const ", False),
        ("*", False),
    ):
        if t.startswith(prefix):
            sc = _parse_scalar(t[len(prefix) :])
            if sc is None:
                break
            const = prefix.endswith("const ")
            ct = sc[0]
            if many:
                has_len = next_t is not None and next_t.strip() == "usize"
                args = [_C.POINTER(ct)] + ([_C.c_size_t] if has_len else [])
                return _Param(
                    "slice" if has_len else "ref",
                    args,
                    ct,
                    const=const,
                    optional=optional,
                    annotation=Any,
                ), len(args)
            return _Param(
                "ref",
                [_C.POINTER(ct)],
                ct,
                const=const,
                optional=optional,
                annotation=Any,
            ), 1
    raise TypeError(f"unsupported Zig parameter type {t!r}")


def _parse_return(t: str):
    t, _optional = _strip_optional(t)
    if t == "void":
        return None, None, "none"
    if (sc := _parse_scalar(t)) is not None:
        return sc[0], sc[1], "scalar"
    if t == "[*:0]const u8":
        return _C.c_char_p, str, "cstr"
    if t in ("*anyopaque", "*const anyopaque"):
        return _C.c_void_p, Any, "scalar"
    raise TypeError(f"unsupported Zig return type {t!r}")


# --------------------------------------------------------------------------- argument marshalling


def _kind_of_format(fmt: str) -> str:
    fmt = fmt.lstrip("@=<>!")
    if fmt in ("d", "f", "e"):
        return "f"
    if fmt in ("b", "h", "i", "l", "q", "n"):
        return "i"
    return "u"  # B H I L Q N ? c


def _buffer(value: Any, ct: Any, *, writable: bool, name: str):
    """Turn a Python object into (ctypes array, element count)."""
    if isinstance(value, (list, tuple)):
        if writable:
            raise TypeError(
                f"{name}: a mutable buffer (array.array, numpy array, bytearray) is required, "
                f"got {type(value).__name__}"
            )
        return (ct * len(value))(*value), len(value)
    try:
        mv = memoryview(value)
    except TypeError:
        raise TypeError(
            f"{name}: expected a list, tuple or buffer object, got {type(value).__name__}"
        ) from None
    size = _C.sizeof(ct)
    want = "f" if ct in _FLOATS else ("i" if _is_signed(ct) else "u")
    if mv.itemsize != size or _kind_of_format(mv.format) != want:
        raise TypeError(
            f"{name}: buffer element type {mv.format!r} does not match Zig element type "
            f"({ct.__name__})"
        )
    if not mv.c_contiguous:
        raise TypeError(f"{name}: buffer must be C-contiguous")
    n = mv.nbytes // size
    if n == 0:
        return (ct * 0)(), 0
    raw = mv.cast("B")
    if mv.readonly:
        if writable:
            raise TypeError(f"{name}: a writable buffer is required")
        return (ct * n).from_buffer_copy(raw), n
    return (ct * n).from_buffer(raw), n


class ZigFunction:
    """A callable wrapper for one exported Zig function."""

    def __init__(self, lib: ctypes.CDLL, name: str, ret: str, params: list[str]):
        self.__name__ = self.__qualname__ = name
        self.zig_signature = f"fn {name}({', '.join(params)}) {ret}"
        self.__doc__ = self.zig_signature
        self._error: TypeError | None = None
        self._params: list[_Param] = []
        self._ret_kind = "none"
        try:
            self._cfunc = getattr(lib, name)
            argtypes, i = [], 0
            while i < len(params):
                p, used = _parse_param(
                    params[i], params[i + 1] if i + 1 < len(params) else None
                )
                self._params.append(p)
                argtypes += p.ctypes_args
                i += used
            restype, ret_ann, self._ret_kind = _parse_return(ret)
            self._cfunc.argtypes = argtypes
            self._cfunc.restype = restype
            self.__annotations__ = {
                f"arg{n}": p.annotation for n, p in enumerate(self._params)
            }
            self.__annotations__["return"] = ret_ann
        except TypeError as e:  # keep the module loadable; fail only when called
            self._error = TypeError(f"{name}: {e}")

    def __call__(self, *args):
        if self._error:
            raise self._error
        if len(args) != len(self._params):
            raise TypeError(
                f"{self.__name__}() takes {len(self._params)} positional argument(s) "
                f"but {len(args)} were given\n    {self.zig_signature}"
            )
        cargs: list[Any] = []
        keep: list[Any] = []  # keep ctypes buffers alive for the duration of the call
        for n, (p, a) in enumerate(zip(self._params, args)):
            label = f"{self.__name__}(arg{n})"
            if p.kind == "cstr":
                if a is None:
                    if not p.optional:
                        raise TypeError(f"{label}: None is not allowed")
                    cargs.append(None)
                else:
                    cargs.append(a.encode("utf-8") if isinstance(a, str) else a)
            elif p.kind == "slice":
                arr, count = _buffer(a, p.ct, writable=not p.const, name=label)
                keep.append(arr)
                cargs += [arr, count]
            else:  # scalar / ref / opaque -> let ctypes validate
                cargs.append(a)
        result = self._cfunc(*cargs)
        if self._ret_kind == "cstr":
            return None if result is None else result.decode("utf-8", "replace")
        return result

    def __repr__(self) -> str:
        return f"<zig {self.zig_signature}>"


class NativeModule:
    """A loaded Zig library. Exported functions are attributes."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._lib = ctypes.CDLL(str(self.path))
        try:
            manifest_fn = self._lib._zigwheel_manifest
        except AttributeError:
            raise ImportError(
                f"{self.path} has no zigwheel manifest - did you call "
                f"`zigwheel.register(...)` in a comptime block?"
            ) from None
        manifest_fn.restype = ctypes.c_char_p
        self.functions: dict[str, ZigFunction] = {}
        for line in manifest_fn().decode().splitlines():
            if not line.strip():
                continue
            name, ret, params = line.split("|")
            fn = ZigFunction(self._lib, name, ret, [p for p in params.split(";") if p])
            self.functions[name] = fn
            setattr(self, name, fn)

    def __dir__(self):
        return sorted(set(super().__dir__()) | set(self.functions))

    def __repr__(self) -> str:
        return f"<NativeModule {self.path.name}: {', '.join(self.functions)}>"


def load(path_without_suffix: str | Path) -> NativeModule:
    """Load ``<path><.so|.dylib|.dll>``. Typical use: ``load(Path(__file__).parent / "_native")``."""
    return NativeModule(Path(str(path_without_suffix) + library_suffix()))
