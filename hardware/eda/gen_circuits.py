#!/usr/bin/env python3
"""Generate CellBridge Base PCB + Reference HV Adapter KiCad netlists and run ERC audit."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
BUILD = ROOT / "hardware" / "build"
sys.path.insert(0, str(Path(__file__).resolve().parent))

from circuit_base import build_base_circuit, emit_base_netlist  # noqa: E402
from circuit_hv_adapter import emit_hv_adapter_netlist  # noqa: E402


def main() -> int:
    BUILD.mkdir(parents=True, exist_ok=True)
    base_net = emit_base_netlist(BUILD / "cellbridge_base.net")
    adapter_net = emit_hv_adapter_netlist(BUILD / "cellbridge_hv_adapter.net")

    # Export structured BOM summary JSON for tests & procurement scripts
    c, _ = build_base_circuit()
    bom_rows = []
    for p in sorted(c.parts, key=lambda x: x.ref):
        bom_rows.append(
            {
                "ref": p.ref,
                "role": p.fields.get("Role", p.ref),
                "value": p.value,
                "footprint": p.footprint,
                "mpn": p.fields.get("MPN", ""),
                "lcsc": p.fields.get("LCSC", ""),
                "jlc_class": p.fields.get("JLC_Class", ""),
                "manufacturer": p.fields.get("Manufacturer", ""),
            }
        )
    (BUILD / "bom_base.json").write_text(json.dumps(bom_rows, indent=2))
    print(f"Generated {base_net.name} ({len(bom_rows)} parts) and {adapter_net.name}")

    # Run static schematic ERC gate on Base PCB netlist (0 FAILs required!)
    erc_script = ROOT / "scripts" / "schematic_erc_audit.py"
    rc = subprocess.run([sys.executable, str(erc_script), str(base_net)], check=False).returncode
    if rc != 0:
        print("schematic_erc_audit.py FAILED on Base PCB netlist!", file=sys.stderr)
        return rc
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
