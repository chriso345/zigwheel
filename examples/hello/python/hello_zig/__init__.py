from pathlib import Path

try:
    from ._zigwheel import load
except ImportError:  # running from a checkout that hasn't been built yet
    raise ImportError(
        "Native library not built. Run `pip install -e .` or `python -m zigwheel develop`."
    ) from None

_native = load(Path(__file__).parent / "_native")

# Re-export whatever you like. Plain assignment keeps IDEs/type-checkers happy;
# `_native.functions` holds everything Zig exported if you prefer to loop.
add = _native.add
fib = _native.fib
is_prime = _native.is_prime
dot = _native.dot
scale_in_place = _native.scale_in_place
greet = _native.greet
mean = _native.mean


def minmax(data):
    """Wrap a Zig out-pointer function in a friendlier Python API."""
    import ctypes

    lo, hi = ctypes.c_double(), ctypes.c_double()
    _native.minmax(data, lo, hi)
    return lo.value, hi.value
