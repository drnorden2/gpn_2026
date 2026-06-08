#!/usr/bin/env bash
#
# Build the boxstream-patched DOSBox from scratch, self-contained in this bundle.
# Clones dosbox-staging @ the pinned commit into build/, drops in the boxstream
# module, applies the integration patch, and builds with Ninja + vcpkg.
#
# Needs internet for the first run (clones dosbox-staging + vcpkg deps).
# Encodes every macOS build fix we hit (see ../README pointer / boxstream/README.md).
#
set -euo pipefail

BUNDLE="$(cd "$(dirname "$0")" && pwd)"
BUILD="$BUNDLE/build"
DBX="$BUILD/dosbox-staging"
COMMIT="e6d6e1dbf34e89f812eec60ea3c665045c088389"
VCPKG_ROOT="${VCPKG_ROOT:-$HOME/vcpkg}"

mkdir -p "$BUILD"

# 1. Host tools (libraries themselves come from vcpkg, below).
command -v brew >/dev/null || { echo "Homebrew required: https://brew.sh"; exit 1; }
for t in cmake ninja pkg-config; do
  command -v "$t" >/dev/null 2>&1 || brew install "$t"
done

# 2. vcpkg — full history required (the manifest baseline commit must resolve;
#    a shallow clone fails). Reused across builds.
if [ ! -x "$VCPKG_ROOT/vcpkg" ]; then
  git clone https://github.com/microsoft/vcpkg.git "$VCPKG_ROOT"
  "$VCPKG_ROOT/bootstrap-vcpkg.sh" -disableMetrics
fi
[ -f "$VCPKG_ROOT/.git/shallow" ] && git -C "$VCPKG_ROOT" fetch --unshallow || true
export VCPKG_ROOT

# 3. dosbox-staging source @ pinned commit.
if [ ! -d "$DBX/.git" ]; then
  git clone https://github.com/dosbox-staging/dosbox-staging.git "$DBX"
fi
git -C "$DBX" fetch origin "$COMMIT" 2>/dev/null || git -C "$DBX" fetch origin
git -C "$DBX" checkout -q "$COMMIT"

# 4. Drop in the boxstream module + (re)apply the integration patch idempotently.
rsync -a --exclude '__pycache__' --exclude 'tests/bench' \
  "$BUNDLE/boxstream/" "$DBX/src/hardware/boxstream/"
rsync -a --exclude '__pycache__' --exclude 'TONE.COM' \
  "$BUNDLE/boxaudio/" "$DBX/src/hardware/boxaudio/"
rsync -a --exclude '__pycache__' \
  "$BUNDLE/boxkeys/" "$DBX/src/hardware/boxkeys/"
git -C "$DBX" checkout -- \
  src/audio/mixer.cpp src/dos/cdrom_image.cpp src/dosbox.cpp \
  src/gui/render/render.cpp src/gui/render/shader_manager.cpp \
  src/hardware/CMakeLists.txt 2>/dev/null || true
git -C "$DBX" apply "$BUNDLE/integration.patch"

# 5. Configure with Ninja (the release-macos preset's Xcode generator fails to
#    find a compiler on CLT-only setups) + vcpkg toolchain, then build.
cmake -S "$DBX" -B "$DBX/build/ninja-release" -G Ninja \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_TOOLCHAIN_FILE="$VCPKG_ROOT/scripts/buildsystems/vcpkg.cmake" \
  -DCMAKE_FIND_PACKAGE_PREFER_CONFIG=ON \
  -DCMAKE_OSX_DEPLOYMENT_TARGET=12.0 \
  -DIS_PRESET_USED=TRUE
cmake --build "$DBX/build/ninja-release" -j"$(sysctl -n hw.ncpu)"

echo
echo "OK -> $DBX/build/ninja-release/dosbox"
echo "Run the demo:  ./run-demo.sh"
echo "Run the tests: python3 boxstream/tests/run_tests.py"
