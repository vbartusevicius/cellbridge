#!/bin/bash
# One-command firmware build:
#   docker compose run --rm -T fw "bash scripts/fw_build.sh [host|adapters|base]"     (default: all three)
# Produces:
#   build/firmware/adapters/{makita,milwaukee,hikoki,dewalt,dyson}.bin
#   build/firmware/manifest.json
#   build/firmware/cellbridge-base.bin
set -euo pipefail
cd "$(dirname "$0")/.."
B=/tmp/fw-build
STEP=${1:-all}

PACKAGES=${PLATFORMIO_CORE_DIR:-/opt/platformio}/packages
pio pkg install --global \
    --tool "platformio/toolchain-gccarmnoneeabi@1.120301.0" \
    --tool "platformio/tool-cmake@3.30.2" \
    --tool "platformio/tool-ninja@1.10.2" >/dev/null
export PATH="$PACKAGES/toolchain-gccarmnoneeabi/bin:$PACKAGES/tool-cmake/bin:$PACKAGES/tool-ninja:$PATH"

host_tests() {
    echo "== host unit tests (ASan/UBSan) =="
    cmake -S firmware -B "$B" -DCMAKE_BUILD_TYPE=Debug -G Ninja
    cmake --build "$B"
    "$B"/cellbridge_tests
    for t in "$B"/test_*; do "$t"; done
}

adapter_images() {
    echo "== STM32G031 adapter images =="
    make -C firmware/target/stm32g031 clean all
    python3 scripts/gen_adapter_manifest.py \
        --adapters-dir build/firmware/adapters \
        --out-cpp build/firmware/generated/adapter_images.cpp \
        --out-json build/firmware/manifest.json
}

base_image() {
    echo "== ESP32-S3 base =="
    pio run -d firmware/target/esp32s3
    cp firmware/target/esp32s3/.pio/build/cellbridge-base/firmware.bin build/firmware/cellbridge-base.bin
}

case "$STEP" in
    host) host_tests ;;
    adapters) adapter_images ;;
    base) adapter_images; base_image ;;
    all) host_tests; adapter_images; base_image ;;
    *) echo "unknown step: $STEP" >&2; exit 2 ;;
esac
ls -la build/firmware build/firmware/adapters 2>/dev/null || true
