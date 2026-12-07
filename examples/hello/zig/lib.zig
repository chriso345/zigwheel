//! Example Zig library exposed to Python.
//!
//! The rules are tiny:
//!   1. Write `pub export fn ...` using C-ABI-friendly types.
//!   2. List the file(s) in the `register` call below.
//! That's it - the Python side discovers names and types by itself.

const std = @import("std");
const zigwheel = @import("zigwheel");

comptime {
    // Add more files to the tuple to expose more functions.
    zigwheel.register(.{ @This(), @import("stats.zig") });
}

/// Scalars map to Python int / float / bool. Use wrapping ops (`+%`) so that
/// overflow behaves identically in every optimize mode.
pub export fn add(a: i64, b: i64) i64 {
    return a +% b;
}

pub export fn fib(n: u32) u64 {
    var a: u64 = 0;
    var b: u64 = 1;
    var i: u32 = 0;
    while (i < n) : (i += 1) {
        const next = a +% b;
        a = b;
        b = next;
    }
    return a;
}

pub export fn is_prime(n: u64) bool {
    if (n < 2) return false;
    if (n % 2 == 0) return n == 2;
    var i: u64 = 3;
    while (i * i <= n) : (i += 2) {
        if (n % i == 0) return false;
    }
    return true;
}

/// A `[*]const T` followed by a `usize` is exposed as ONE Python argument:
/// any list/tuple or buffer (array.array, numpy array, bytes, ...).
pub export fn dot(a: [*]const f64, a_len: usize, b: [*]const f64, b_len: usize) f64 {
    const n = @min(a_len, b_len);
    var acc: f64 = 0;
    for (a[0..n], b[0..n]) |x, y| acc += x * y;
    return acc;
}

/// A mutable `[*]T` + `usize` requires a writable buffer and is modified
/// in place (zero-copy).
pub export fn scale_in_place(data: [*]f64, len: usize, factor: f64) void {
    for (data[0..len]) |*x| x.* *= factor;
}

/// `[*:0]const u8` is a C string: Python `str` in, `str` out.
/// Returned strings are copied by Python, so they must point to memory that
/// outlives the call (static data or a buffer like this one).
var greeting_buf: [256]u8 = undefined;

pub export fn greet(name: [*:0]const u8) [*:0]const u8 {
    const n = std.mem.span(name);
    return std.fmt.bufPrintSentinel(&greeting_buf, "Hello, {s}! (from Zig {s})", .{ n, @import("builtin").zig_version_string }, 0) catch "Hello!";
}
