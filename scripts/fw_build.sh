#!/bin/bash
# One-command firmware build (run inside the fw docker service):
#   python3 scripts/drun.py fw "bash scripts/fw_build.sh"
# Produces:
#   build/firmware/adapters/{makita,milwaukee,hikoki,dewalt,dyson}.bin
#   build/firmware/manifest.json
#   build/firmware/cellbridge-base.bin   (only when ESP-IDF available)
set -euo pipefail
cd "$(dirname "$0")/.."
B=/tmp/fw-build

echo "== host unit tests (ASan/UBSan) =="
cmake -S firmware -B "$B" -DCMAKE_BUILD_TYPE=Debug -G Ninja
cmake --build "$B"
"$B"/cellbridge_tests
for t in "$B"/test_*; do "$t"; done

echo "== STM32G031 adapter images =="
make -C firmware/target/stm32g031 clean all

echo "== manifest =="
mkdir -p build/firmware
python3 scripts/gen_adapter_manifest.py \
    --adapters-dir build/firmware/adapters \
    --out-cpp build/firmware/generated/adapter_images.cpp \
    --out-json build/firmware/manifest.json

echo "== ESP32-S3 base =="
if command -v idf.py >/dev/null; then
    (cd firmware/target/esp32s3 && idf.py build)
    cp firmware/target/esp32s3/build/cellbridge_base.bin build/firmware/cellbridge-base.bin
elif command -v pio >/dev/null; then
    (cd firmware/target/esp32s3 && pio run)
    cp firmware/target/esp32s3/.pio/build/cellbridge-base/firmware.bin build/firmware/cellbridge-base.bin
else
    echo "NO ESP TOOLCHAIN — run: docker run --rm -v \$PWD:/work \"
    echo "  -v pio-core:/opt/platformio -w /work/firmware/target/esp32s3 \"
    echo "  cellbridge/fw-esp:1.0 pio run"
fi
ls -la build/firmware build/firmware/adapters || true
