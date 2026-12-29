//! Opt-in join/serve diagnostics.
//!
//! A failed join reports one catch-all sentence, which cannot distinguish "computed the wrong
//! address" from "reached nobody" from "reached the host and failed the Noise handshake". These
//! helpers print the evidence needed to tell those apart, and print nothing at all unless asked.
//!
//! Never log a credential or a deterministic password verifier. Report protocol stage,
//! timing and outcome without a PSK fingerprint, network id or peer address.

use std::sync::OnceLock;

/// Diagnostics are on when `MESHTOR_DIAG` is set to anything but `0`/empty, or when `RUST_LOG`
/// already mentions this crate (so one env var turns on arti's tracing and ours together).
pub fn enabled() -> bool {
    static ON: OnceLock<bool> = OnceLock::new();
    *ON.get_or_init(|| {
        match std::env::var("MESHTOR_DIAG") {
            Ok(v) if !v.is_empty() && v != "0" => return true,
            _ => {}
        }
        std::env::var("RUST_LOG")
            .map(|v| v.contains("meshtor"))
            .unwrap_or(false)
    })
}

#[doc(hidden)]
pub fn emit(args: std::fmt::Arguments<'_>) {
    if enabled() {
        eprintln!("[diag] {args}");
    }
}

/// Print a diagnostic line, or nothing when diagnostics are off.
#[macro_export]
macro_rules! diag {
    ($($t:tt)*) => { $crate::diag::emit(format_args!($($t)*)) };
}
