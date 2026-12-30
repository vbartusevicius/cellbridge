"""Generate the embedded adapter-image table + manifest.json.

Reads build/firmware/adapters/<brand>.bin (produced by the ARM build) and emits:
  - build/firmware/manifest.json
  - <out_cpp> implementing cellbridge::adapter::kEmbeddedImages

With --synthetic, deterministic pseudo-images are generated instead (host
tests only — never shipped). Brand metadata is parsed from Brands.hpp so the
table and firmware versions can never drift.
"""

from __future__ import annotations

import argparse
import binascii
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BRANDS_HPP = ROOT / "firmware" / "adapter" / "Brands.hpp"

STRAP = {"makita": 0x50, "milwaukee": 0x51, "hikoki": 0x52, "dewalt": 0x53, "xgt": 0x55}
BRAND_CODE = {"makita": 1, "milwaukee": 2, "hikoki": 3, "dewalt": 4, "xgt": 6}


def parse_versions() -> dict[str, int]:
    """fw_version is the 3rd field of each kBrands row (0x0100 style)."""
    text = BRANDS_HPP.read_text()
    rows = re.findall(r"\{brand::k(\w+),\s*\d+U,\s*(0x[0-9A-Fa-f]+)U", text)
    name_map = {
        "MakitaLxt": "makita", "MilwaukeeM18": "milwaukee",
        "HikokiMultiVolt": "hikoki", "DewaltFlexVolt": "dewalt",
        "Xgt40V": "xgt",
    }
    out = {}
    for cpp_name, ver in rows:
        key = name_map[cpp_name]
        out[key] = int(ver, 16)
    if len(out) != len(BRAND_CODE):
        sys.exit(f"expected {len(BRAND_CODE)} brands in {BRANDS_HPP}, got {sorted(out)}")
    return out


def synth_image(brand: str, version: int) -> bytes:
    """Deterministic pseudo-image for host tests only."""
    code = BRAND_CODE[brand]
    size = 4096 + code * 257
    img = bytearray(size)
    img[0:4] = b"CBFW"
    img[4] = code
    img[5] = version & 0xFF
    img[6] = (version >> 8) & 0xFF
    for i in range(8, size):
        img[i] = (i * 31 + code) & 0xFF
    return bytes(img)


def git_hash() -> int:
    import subprocess
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()
        return int(out[:8], 16)
    except (OSError, subprocess.CalledProcessError):
        return 0


def adapter_src_hash() -> str:
    """sha256 over every adapter build input — must match the Makefile's list."""
    import hashlib

    tgt = ROOT / "firmware" / "target" / "stm32g031"
    # Must mirror the Makefile exactly: $(sort $(wildcard ../../adapter/*.cpp
    # ../../adapter/*.hpp) $(wildcard *.cpp *.h *.ld) Makefile) — one sorted
    # token list where "../../adapter/…" sorts before bare "Makefile" which
    # sorts before "hal_stm32.cpp" etc., then a plain cat of file bytes.
    names = sorted(
        [f"../../adapter/{f.name}"
         for f in (ROOT / "firmware" / "adapter").glob("*.cpp")]
        + [f"../../adapter/{f.name}"
           for f in (ROOT / "firmware" / "adapter").glob("*.hpp")]
        + [f.name for f in tgt.glob("*.cpp")]
        + [f.name for f in tgt.glob("*.h")]
        + [f.name for f in tgt.glob("*.ld")]
        + ["Makefile"]
    )
    h = hashlib.sha256()
    for n in names:
        h.update((tgt / n).read_bytes())
    return h.hexdigest()


def check_staleness(adapters_dir: Path, brands: list[str], expected: str) -> None:
    """Fail the build if a .bin or its .srchash sidecar is stale."""
    for brand in brands:
        sidecar = adapters_dir / f"{brand}.srchash"
        binf = adapters_dir / f"{brand}.bin"
        if not sidecar.exists():
            sys.exit(f"{sidecar} missing — rebuild adapters (make -C firmware/target/stm32g031)")
        if sidecar.read_text().strip() != expected:
            sys.exit(
                f"{brand}.bin is STALE: built from different sources "
                f"({sidecar.read_text().strip()[:8]} != current {expected[:8]}). "
                "Rebuild: make -C firmware/target/stm32g031"
            )
        if binf.stat().st_mtime < (ROOT / "firmware" / "adapter" / "AdapterCore.cpp").stat().st_mtime:
            sys.exit(f"{binf} older than adapter sources — rebuild adapters")


def read_embedded_version(data: bytes, brand: str) -> int:
    """Read the fw_version baked into an adapter .bin's ImageHeader.

    The header (see firmware/target/stm32g031/startup.cpp) lives in the
    .image_header section, which objcopy places after the .isr_vector table
    (not at offset 0). Scan the first 1 KiB for the magic 'CBFW'
    (0x57464243 LE), then read brand_code + fw_version from the next 8 bytes.
    Returns the embedded fw_version, or -1 if the header is absent/corrupt.
    """
    if len(data) < 12:
        return -1
    import struct
    scan = min(len(data) - 12, 1024)
    for i in range(scan):
        if struct.unpack_from("<I", data, i)[0] != 0x57464243:
            continue
        bcode, fver = struct.unpack_from("<II", data, i + 4)
        if bcode != BRAND_CODE[brand]:
            return -1
        return fver
    return -1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--adapters-dir", type=Path, default=ROOT / "build/firmware/adapters")
    ap.add_argument("--out-json", type=Path, default=ROOT / "build/firmware/manifest.json")
    ap.add_argument("--out-cpp", type=Path, required=True)
    ap.add_argument("--synthetic", action="store_true", help="host tests only")
    args = ap.parse_args()

    versions = parse_versions()
    ghash = git_hash()
    shash = adapter_src_hash()
    if not args.synthetic:
        check_staleness(args.adapters_dir, list(versions), shash)
    images = []
    for brand, ver in versions.items():
        if args.synthetic:
            data = synth_image(brand, ver)
        else:
            path = args.adapters_dir / f"{brand}.bin"
            if not path.exists():
                sys.exit(f"missing adapter image {path} (build adapters first)")
            data = path.read_bytes()
            # Verify the binary's embedded fw_version matches Brands.hpp.
            # A mismatch means the .bin was built from a stale Brands.hpp
            # (or the Makefile's VER_* drifted from the table).
            embedded = read_embedded_version(data, brand)
            if embedded != ver:
                sys.exit(
                    f"{brand}.bin embedded fw_version 0x{embedded:04X} != "
                    f"Brands.hpp 0x{ver:04X} — rebuild adapters from the "
                    f"current Brands.hpp (make -C firmware/target/stm32g031)"
                )
        if not (0 < len(data) < 64 * 1024):
            sys.exit(f"{brand}.bin size {len(data)} outside 1..65535")
        images.append(
            {
                "brand": brand,
                "brand_code": BRAND_CODE[brand],
                "strap_addr": STRAP[brand],
                "fw_version": ver,
                "size": len(data),
                "crc32": binascii.crc32(data) & 0xFFFFFFFF,
                "git": ghash,
                "src_hash": int(shash[:8], 16),
                "data": data,
            }
        )

    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(
        json.dumps(
            [
                {k: v for k, v in e.items() if k != "data"}
                | {"file": f"adapters/{e['brand']}.bin"}
                for e in images
            ],
            indent=2,
        )
        + "\n"
    )

    args.out_cpp.parent.mkdir(parents=True, exist_ok=True)
    parts = [
        "// GENERATED by scripts/gen_adapter_manifest.py — DO NOT EDIT",
        '#include "adapter/AdapterManifest.hpp"',
        "",
    ]
    for e in images:
        hexs = ", ".join(f"0x{b:02X}" for b in e["data"])
        parts.append(f"static const unsigned char img_{e['brand']}[] = {{{hexs}}};")
    parts.append("namespace cellbridge::adapter {")
    parts.append("const EmbeddedImage kEmbeddedImages[kExpectedImageCount] = {")
    for e in images:
        parts.append(
            f"    {{0x{e['brand_code']:02X}U, 0x{e['strap_addr']:02X}U, "
            f"0x{e['fw_version']:04X}U, {e['size']}U, 0x{e['crc32']:08X}U, "
            f"0x{e['git']:08X}U, 0x{e['src_hash']:08X}U, img_{e['brand']}}},"
        )
    parts.append("};")
    parts.append("const std::size_t kEmbeddedImageCount = kExpectedImageCount;")
    parts.append("}  // namespace cellbridge::adapter")
    args.out_cpp.write_text("\n".join(parts) + "\n")
    print(f"manifest: {len(images)} images -> {args.out_json}, {args.out_cpp}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
