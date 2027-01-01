#!/bin/bash
# Build as a normal user on an x86-64 Linux machine.
set -euo pipefail
umask 077
[[ $EUID != 0 && $(uname -sm) == 'Linux x86_64' ]] || {
    echo "Build the programs on x86-64 Linux as a normal user." >&2
    exit 1
}
cd "$(dirname "$0")"
project=$PWD
scratch=$(mktemp -d /tmp/meshtor-build.XXXXXXXX)
trap 'rm -rf -- "$scratch"' EXIT
mkdir -p "$scratch/src/bin/live" "$scratch/tests" out/bin
cp vendor/meshtor/{Cargo.toml,Cargo.lock,LICENSE} "$scratch/"
cp vendor/meshtor/src/*.rs "$scratch/src/"
cp vendor/meshtor/tests/credentials.rs "$scratch/tests/"
cp src/live.rs "$scratch/src/bin/live/main.rs"
cp src/gateway.rs src/social.rs src/local.rs src/quality.rs src/circuits.rs "$scratch/src/bin/live/"
cp src/games.rs "$scratch/src/bin/"
export CARGO_BUILD_JOBS="${CARGO_BUILD_JOBS:-4}"
export CARGO_PROFILE_RELEASE_LTO=thin CARGO_PROFILE_RELEASE_CODEGEN_UNITS=8
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$project/build/target}"
export RUSTFLAGS="${RUSTFLAGS:---remap-path-prefix=$HOME=home --remap-path-prefix=$HOME/.cargo=cargo --remap-path-prefix=$HOME/.rustup=rust} --remap-path-prefix=$scratch=build"
cd "$scratch"
# Link tests share the process-wide 16-link limit and peer timing settings.
# Keep independent networks from using each other's link allowance.
RUST_TEST_THREADS=1 cargo test --locked --release --features tor
cargo build --locked --release --features tor --bins
for name in meshtor live games; do
    install -m 0755 "$CARGO_TARGET_DIR/release/$name" "$project/out/bin/$name"
done
