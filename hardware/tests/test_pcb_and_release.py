"""Generator-independent KiCad 10 PCB DRC, Connectivity, Track Hygiene, Copper & JLCPCB Release tests."""

from __future__ import annotations

import json
import math
import subprocess
import sys
import zipfile
from pathlib import Path

import pcbnew

ROOT = Path(__file__).resolve().parent.parent.parent
BUILD = ROOT / "hardware" / "build"
REL = ROOT / "hardware" / "releases" / "evt-reva" / "board"
PCB_PATH = BUILD / "cellbridge_base.kicad_pcb"

sys.path.insert(0, str(ROOT / "hardware" / "eda"))
import track_joints  # noqa: E402


def test_pcb_drc_zero_errors_and_zero_unrouted() -> None:
    assert PCB_PATH.exists(), "Build PCB first via hardware/eda/build_pcb.py"
    rpt = BUILD / "drc_pytest.json"
    subprocess.run(
        ["kicad-cli", "pcb", "drc", "--severity-all", "--format", "json", "-o", str(rpt), str(PCB_PATH)],
        check=True,
        capture_output=True,
    )
    data = json.loads(rpt.read_text())
    errors = [v for v in data.get("violations", []) if v.get("severity") == "error"]
    unconn = data.get("unconnected_items", [])
    assert len(errors) == 0, f"Found {len(errors)} DRC errors: {errors[:5]}"
    assert len(unconn) == 0, f"Found {len(unconn)} unrouted connections: {unconn[:5]}"


def test_track_joints_zero_anomalies_and_copper_continuity() -> None:
    board = pcbnew.LoadBoard(str(PCB_PATH))
    assert track_joints.count_planar_anomalies(board) == 0
    stats = track_joints.track_stats(board)
    assert stats["traces"] > 1000
    assert stats["vias"] > 100

    # Verify routed copper resistance of PACK_POS & PACK_NEG high-current paths (1 oz Cu = 0.5 mOhm/sq)
    sheet_ohm_per_sq = 0.0005  # 35 um (1 oz) copper
    for net_name in ("PACK_POS", "PACK_NEG"):
        nc = board.GetNetcodeFromNetname(net_name)
        segs = [t for t in board.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T and t.GetNetCode() == nc]
        assert len(segs) > 0, f"No copper traces found on {net_name}"
        r_total = sum(
            sheet_ohm_per_sq
            * math.hypot(pcbnew.ToMM(t.GetEnd().x - t.GetStart().x), pcbnew.ToMM(t.GetEnd().y - t.GetStart().y))
            / max(pcbnew.ToMM(t.GetWidth()), 0.1)
            for t in segs
        )
        assert r_total < 0.25, f"{net_name} trace resistance {r_total:.3f} Ohm too high"


def test_evt_release_pack_and_jlc_cpl_audit_pass() -> None:
    gerb_zip = REL / "cellbridge_base_gerbers.zip"
    bom_csv = REL / "cellbridge_base_bom_jlc.csv"
    cpl_csv = REL / "cellbridge_base_cpl_jlc.csv"
    assert gerb_zip.exists() and bom_csv.exists() and cpl_csv.exists()

    with zipfile.ZipFile(gerb_zip) as zf:
        names = zf.namelist()
        assert len(names) >= 11, f"Incomplete Gerber ZIP: {names}"
        assert any(n.endswith(".drl") for n in names), "Missing Excellon drill file"

    res = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "jlc_cpl_audit.py"), str(PCB_PATH), str(bom_csv), str(cpl_csv)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"jlc_cpl_audit.py failed:\n{res.stdout}\n{res.stderr}"
    assert "0 FAILs" in res.stdout

    # Verify ALL 5 crisp 200% PCB SVGs exist directly in hardware/releases/evt-reva/board/ & parse as valid XML!
    import xml.etree.ElementTree as ET
    for name in ("pcb_top.svg", "pcb_bottom.svg", "pcb_in1_gnd.svg", "pcb_in2_pwr.svg", "pcb_all_layers_sheet.svg"):
        p = REL / name
        assert p.is_file() and p.stat().st_size > 10_000, f"Missing or tiny release PCB SVG: {p}"
        ET.fromstring(p.read_text(encoding="utf-8"))
