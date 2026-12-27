#!/usr/bin/env python3
"""Widen existing PACK_POS tracks on the base board as far as DRC clearances allow.

All segments are widened to 2.0 mm; only segments implicated in DRC violations are
stepped down 2.0 -> 1.6 -> 1.2 -> original. No re-routing: SetWidth only.
Result is written back to hardware/build/cellbridge_base.kicad_pcb for freezing
into hardware/layout/base/.
"""

from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

import pcbnew

ROOT = Path(__file__).resolve().parent.parent.parent
BUILD = ROOT / "hardware" / "build"
PCB_PATH = BUILD / "cellbridge_base.kicad_pcb"
RPT = BUILD / "drc_widen.json"
NETS = ("PACK_POS",)
WIDTHS_MM = (2.0, 1.6, 1.2)


def run_drc(pcb: Path) -> tuple[int, int, list[dict]]:
    subprocess.run(
        ["kicad-cli", "pcb", "drc", "--severity-all", "--format", "json", "-o", str(RPT), str(pcb)],
        check=False, capture_output=True, text=True,
    )
    data = json.loads(RPT.read_text())
    errs = [v for v in data.get("violations", []) if v.get("severity") == "error"]
    return len(errs), len(data.get("unconnected_items", [])), errs


def seg_key(t) -> tuple:
    return (t.GetLayer(), t.GetStart().x, t.GetStart().y, t.GetEnd().x, t.GetEnd().y)


def violation_uuids(errs) -> set[str]:
    out = set()
    for v in errs:
        for it in v.get("items", []):
            if it.get("uuid"):
                out.add(it["uuid"])
    return out


def main() -> int:
    board = pcbnew.LoadBoard(str(PCB_PATH))
    segs = []
    for net_name in NETS:
        nc = board.GetNetcodeFromNetname(net_name)
        segs += [t for t in board.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T and t.GetNetCode() == nc]
    print(f"{len(segs)} segments on {NETS}")
    orig = {seg_key(t): pcbnew.ToMM(t.GetWidth()) for t in segs}
    width_of = dict(orig)

    def apply():
        for t in segs:
            t.SetWidth(pcbnew.FromMM(width_of[seg_key(t)]))
        board.Save(str(PCB_PATH))

    # Pass 1: everything at 2.0 mm
    for k in width_of:
        width_of[k] = WIDTHS_MM[0]
    apply()
    n_err, n_unc, errs = run_drc(PCB_PATH)
    print(f"  all {WIDTHS_MM[0]} mm -> DRC errors={n_err} unrouted={n_unc}")

    # Iterative descent: every implicated segment steps down one notch
    # (2.0 -> 1.6 -> 1.2 -> orig) until DRC is clean or nothing can shrink.
    ladder = [w for w in WIDTHS_MM] + [None]  # None -> restore original width
    for _pass in range(12):
        if n_err == 0 and n_unc == 0:
            break
        bad_uuids = violation_uuids(errs)
        bad = [t for t in segs if t.m_Uuid.AsString() in bad_uuids]
        if not bad:
            break
        moved = 0
        for t in bad:
            k = seg_key(t)
            cur = width_of[k]
            nxt = next((w for w in ladder if w is not None and w < cur - 1e-6), None)
            if nxt is None and cur != orig[k]:
                nxt = orig[k]
            if nxt is not None and nxt != cur:
                width_of[k] = nxt
                moved += 1
        if not moved:
            break
        apply()
        n_err, n_unc, errs = run_drc(PCB_PATH)
        print(f"  pass{_pass}: {moved} segs narrowed -> DRC errors={n_err} unrouted={n_unc}")

    sheet = 0.0005
    for net_name in NETS:
        nc = board.GetNetcodeFromNetname(net_name)
        r = sum(
            sheet * math.hypot(pcbnew.ToMM(t.GetEnd().x - t.GetStart().x), pcbnew.ToMM(t.GetEnd().y - t.GetStart().y))
            / max(pcbnew.ToMM(t.GetWidth()), 0.1)
            for t in board.GetTracks()
            if t.Type() == pcbnew.PCB_TRACE_T and t.GetNetCode() == nc
        )
        widths = sorted({round(width_of[seg_key(t)], 2) for t in segs})
        print(f"{net_name}: R={r:.3f} ohm, seg widths={widths} mm")
    print(f"FINAL DRC errors={n_err} unrouted={n_unc}")
    return 0 if (n_err == 0 and n_unc == 0) else 1


if __name__ == "__main__":
    sys.exit(main())
