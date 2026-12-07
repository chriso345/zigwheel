//! zigwheel: Zig-side helper. Call `zigwheel.register(...)` once (inside a
//! `comptime` block) and every `pub export fn` in the given module(s) becomes
//! discoverable from Python, with its signature, via reflection.
//!
//!     comptime { zigwheel.register(@This()); }
//!     comptime { zigwheel.register(.{ @This(), @import("stats.zig") }); }

const std = @import("std");

fn isCFn(comptime T: type) bool {
    const info = @typeInfo(T);
    if (info != .@"fn") return false;
    return std.meta.eql(info.@"fn".attrs.@"callconv", std.builtin.CallingConvention.c);
}

fn describe(comptime M: type) []const u8 {
    @setEvalBranchQuota(1_000_000);
    var out: []const u8 = "";
    for (@typeInfo(M).@"struct".decl_names) |name| {
        const T = @TypeOf(@field(M, name));
        if (!isCFn(T)) continue;
        const f = @typeInfo(T).@"fn";
        if (f.return_type == null) continue;
        out = out ++ name ++ "|" ++ @typeName(f.return_type.?) ++ "|";
        for (f.param_types) |p| out = out ++ @typeName(p.?) ++ ";";
        out = out ++ "\n";
    }
    return out;
}

fn manifestText(comptime modules: anytype) []const u8 {
    if (@TypeOf(modules) == type) return describe(modules);
    var out: []const u8 = "";
    inline for (modules) |m| out = out ++ describe(m);
    return out;
}

pub fn register(comptime modules: anytype) void {
    const text = comptime manifestText(modules) ++ "\x00";
    const S = struct {
        fn manifest() callconv(.c) [*:0]const u8 {
            return @ptrCast(text.ptr);
        }
    };
    @export(&S.manifest, .{ .name = "_zigwheel_manifest" });
}
