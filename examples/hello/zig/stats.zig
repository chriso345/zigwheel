//! A second file: only needs to be listed in `register(...)` in root.zig

pub export fn mean(data: [*]const f64, len: usize) f64 {
    if (len == 0) return 0;
    var s: f64 = 0;
    for (data[0..len]) |x| s += x;
    return s / @as(f64, @floatFromInt(len));
}

pub export fn minmax(data: [*]const f64, len: usize, out_min: *f64, out_max: *f64) void {
    if (len == 0) return;
    var lo = data[0];
    var hi = data[0];
    for (data[1..len]) |x| {
        lo = @min(lo, x);
        hi = @max(hi, x);
    }
    out_min.* = lo;
    out_max.* = hi;
}
