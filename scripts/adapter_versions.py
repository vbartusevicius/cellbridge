#!/usr/bin/env python3
"""Parse firmware/adapter/Brands.hpp and emit per-brand version macros.

Single source of truth: the ``kBrands`` table in ``Brands.hpp`` holds the
``fw_version`` for every adapter. This script extracts those versions and
prints ``VER_<brand>=0xNNNN`` lines (one per brand, in table order) for
``firmware/target/stm32g031/Makefile`` to ``$(shell)``-include. The Makefile
no longer hand-maintains a second version table.

Usage::

    python3 scripts/adapter_versions.py            # print VER_<brand>=...
    python3 scripts/adapter_versions.py --make      # same, for $(eval)
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BRANDS_HPP = ROOT / "firmware" / "adapter" / "Brands.hpp"

# Brand name -> Makefile target stem (matches the Makefile's BRANDS list order).
BRAND_ORDER = ["makita", "milwaukee", "hikoki", "dewalt", "dyson"]

# Each kBrands row starts with brand::<Name>(...). Capture the brand enum name.
_BRAND_RE = re.compile(r"brand::k([A-Za-z0-9_]+)\b")
# fw_version is the 3rd field of the BrandConfig aggregate. The table uses
# hex literals like 0x0100U. Capture the hex value of the 3rd field.
_ROW_RE = re.compile(
    r"\{\s*brand::k[A-Za-z0-9_]+\s*,\s*\d+U\s*,\s*(0x[0-9A-Fa-f]+)U\s*,",
)


def parse_versions() -> list[tuple[str, int]]:
    """Return [(brand_stem, fw_version), ...] in table order."""
    text = BRANDS_HPP.read_text(encoding="utf-8")
    # Isolate the kBrands[] = { ... }; block.
    start = text.find("constexpr BrandConfig kBrands[]")
    if start < 0:
        raise RuntimeError("kBrands table not found in Brands.hpp")
    end = text.find("};", start)
    block = text[start:end]
    rows: list[tuple[str, int]] = []
    for line in block.splitlines():
        m_row = _ROW_RE.search(line)
        m_brand = _BRAND_RE.search(line)
        if m_row and m_brand:
            name = m_brand.group(1)
            stem = _stem_for(name)
            rows.append((stem, int(m_row.group(1), 16)))
    if len(rows) != len(BRAND_ORDER):
        raise RuntimeError(
            f"expected {len(BRAND_ORDER)} brand rows, parsed {len(rows)}"
        )
    # Verify the parsed order matches BRAND_ORDER.
    for (stem, _), expected in zip(rows, BRAND_ORDER):
        if stem != expected:
            raise RuntimeError(
                f"brand order mismatch: parsed {stem}, expected {expected}"
            )
    return rows


def _stem_for(brand_name: str) -> str:
    """Map a CamelCase brand enum name to the lowercase Makefile stem."""
    # kMakitaLxt -> makita, kMilwaukeeM18 -> milwaukee, kHikokiMultiVolt -> hikoki,
    # kDewaltFlexVolt -> dewalt, kDysonV6V15 -> dyson.
    name = brand_name
    for prefix in ("Makita", "Milwaukee", "Hikoki", "Dewalt", "Dyson"):
        if name.startswith(prefix):
            return prefix.lower()
    raise RuntimeError(f"unknown brand name: {brand_name}")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--make",
        action="store_true",
        help="emit lines suitable for Makefile $(eval) inclusion",
    )
    _ = ap.parse_args(argv)
    rows = parse_versions()
    for stem, ver in rows:
        print(f"VER_{stem}=0x{ver:04X}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
