#!/usr/bin/env python3
"""Export real board envelopes from the six RELEASED .kicad_pcb files.

Writes ``mechanical/cad/board_envelopes.json``: per board outline size,
mounting holes (x, y, drill), and every part
{ref, footprint, side, x0, x1, y0, y1, height} in CadQuery axes
(board centre = 0,0; Y up = -KiCad Y).

Heights (mm) by footprint — unknown footprint raises (never guess).
Run inside the ``eda`` container via ``scripts/drun.py eda``.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pcbnew

ROOT = Path(__file__).resolve().parent.parent.parent
RELEASE_DIR = ROOT / "hardware" / "releases" / "evt-reva"
OUT_PATH = ROOT / "mechanical" / "cad" / "board_envelopes.json"

BOARDS = {
    "base": RELEASE_DIR / "board" / "cellbridge_base.kicad_pcb",
    "makita_lxt": RELEASE_DIR / "adapters" / "makita_lxt" / "adapter_makita_lxt.kicad_pcb",
    "milwaukee_m18": RELEASE_DIR / "adapters" / "milwaukee_m18" / "adapter_milwaukee_m18.kicad_pcb",
    "hikoki_multivolt": RELEASE_DIR / "adapters" / "hikoki_multivolt" / "adapter_hikoki_multivolt.kicad_pcb",
    "dewalt_20v_60v": RELEASE_DIR / "adapters" / "dewalt_20v_60v" / "adapter_dewalt_20v_60v.kicad_pcb",
    "dyson_v6_v15": RELEASE_DIR / "adapters" / "dyson_v6_v15" / "adapter_dyson_v6_v15.kicad_pcb",
}

# Footprint name (substring match, first match wins) -> height above PCB face (mm).
# Sourced from datasheets / IPC-7351 nominal body heights.  Unknown -> raise.
HEIGHT_TABLE: list[tuple[str, float]] = [
    ("R_0805", 0.6),
    ("R_1206", 0.6),
    ("R_2512", 0.7),
    ("C_0805", 1.35),
    ("C_1206", 1.8),
    ("L_1206", 1.3),
    ("L_1008", 1.2),
    ("D_SOD-123", 1.3),
    ("D_SMA", 2.3),
    ("D_SMB", 2.45),
    ("D_SMC", 2.6),
    ("SOT-23-5", 1.45),
    ("SOT-23-6", 1.45),
    ("SOT-23", 1.2),
    ("SO-PowerPAD", 1.75),
    ("SOIC-8_5.3x5.3", 2.15),
    ("SOIC-8_3.9x4.9", 1.75),
    ("TSSOP-20", 1.2),
    ("MSOP-10", 1.1),
    ("WQFN", 0.8),
    ("TO-252", 2.4),
    ("ESP32-S3-WROOM-1", 3.2),
    ("G6K-2F-Y", 5.4),
    ("SWPA5040", 4.1),
    ("SNR.1050", 5.2),
    ("Fuse_2512", 2.7),
    ("Fuse_1812", 1.7),
    ("TS-1187A", 1.5),
    ("TYPE-C-31-M-12", 3.3),
    ("BarrelJack", 11.0),
    ("SK6805-EC20", 0.7),
    ("TestPoint_Pad", 0.1),
    ("MountingHole", 0.0),
    # JST-XH vertical headers: plastic body 5.9 mm above PCB, pins reach 6.0 mm.
    ("JST_XH", 5.9),
    # PinHeader 2x09 on base = 2.5 plastic + 6.0 pins (bottom side, total 8.5 mm).
    ("PinHeader_2x09", 8.5),
    ("PinHeader_1x08", 8.5),
    # PinSocket 2x09 on adapters: 8.5 mm plastic body above PCB.
    ("PinSocket_2x09", 8.5),
    # SolderWire (J4/J2/J3/P1/P2): wires soldered in holes, 3.0 mm both sides.
    ("SolderWire", 3.0),
]

# Footprints whose height applies on the BOTTOM side (height grows downward).
BOTTOM_SIDE_FOOTPRINTS = {"PinHeader_2x09", "PinHeader_1x08"}

# Connectors/parts that must touch their mating part (exempt from 0.25 mm clearance).
CONTACT_EXEMPT = {
    "USB_C_Receptacle_HRO_TYPE-C-31-M-12",
    "BarrelJack",
    "PinHeader_2x09",
    "PinSocket_2x09",
    "JST_XH",
    "SolderWire",
    "SW_Push",  # tactile switches pressed by plungers
}


def height_for(footprint: str) -> float:
    for key, h in HEIGHT_TABLE:
        if key in footprint:
            return h
    raise ValueError(f"unknown footprint height: {footprint!r}")


def is_bottom_side(fp) -> bool:
    """True if the footprint is on B.Cu (flipped)."""
    return fp.GetLayer() == pcbnew.B_Cu


def footprint_bbox(fp) -> tuple[float, float, float, float]:
    """Return (x0, x1, y0, y1) of the F.Fab/B.Fab graphics bbox in mm,
    else the pad bbox. KiCad Y-down; returned in KiCad axes (not flipped)."""
    # Try F.Fab / B.Fab graphical items first (true body outline).
    x0 = x1 = y0 = y1 = None
    for item in fp.GraphicalItems():
        if not hasattr(item, "GetShape"):
            continue
        if item.GetLayer() not in (pcbnew.F_Fab, pcbnew.B_Fab):
            continue
        shape = item.GetShape()
        if shape in (pcbnew.S_SEGMENT, pcbnew.S_RECT):
            sx, sy = item.GetStartX() / 1e6, item.GetStartY() / 1e6
            ex, ey = item.GetEndX() / 1e6, item.GetEndY() / 1e6
            xs, xe = min(sx, ex), max(sx, ex)
            ys, ye = min(sy, ey), max(sy, ey)
            if x0 is None:
                x0, x1, y0, y1 = xs, xe, ys, ye
            else:
                x0, x1 = min(x0, xs), max(x1, xe)
                y0, y1 = min(y0, ys), max(y1, ye)
    if x0 is not None:
        return x0, x1, y0, y1
    # Fallback: pad bbox.
    pads = list(fp.Pads())
    if not pads:
        cx, cy = fp.GetPosition().x / 1e6, fp.GetPosition().y / 1e6
        return cx, cx, cy, cy
    x0 = x1 = y0 = y1 = None
    for p in pads:
        bx = p.GetBoundingBox()
        xs, xe = bx.GetLeft() / 1e6, bx.GetRight() / 1e6
        ys, ye = bx.GetTop() / 1e6, bx.GetBottom() / 1e6
        if x0 is None:
            x0, x1, y0, y1 = xs, xe, ys, ye
        else:
            x0, x1 = min(x0, xs), max(x1, xe)
            y0, y1 = min(y0, ys), max(y1, ye)
    return x0, x1, y0, y1


def board_outline(board) -> tuple[float, float, float, float]:
    """Return (x0, x1, y0, y1) of the Edge.Cuts outline in mm (KiCad axes)."""
    x0 = x1 = y0 = y1 = None
    for drawing in board.GetDrawings():
        if drawing.GetLayer() != pcbnew.Edge_Cuts:
            continue
        shape = drawing.GetShape()
        if shape in (pcbnew.S_SEGMENT, pcbnew.S_RECT):
            sx, sy = drawing.GetStartX() / 1e6, drawing.GetStartY() / 1e6
            ex, ey = drawing.GetEndX() / 1e6, drawing.GetEndY() / 1e6
            xs, xe = min(sx, ex), max(sx, ex)
            ys, ye = min(sy, ey), max(sy, ey)
            if x0 is None:
                x0, x1, y0, y1 = xs, xe, ys, ye
            else:
                x0, x1 = min(x0, xs), max(x1, xe)
                y0, y1 = min(y0, ys), max(y1, ye)
    if x0 is None:
        raise RuntimeError("no Edge.Cuts found")
    return x0, x1, y0, y1


def mounting_holes(board) -> list[dict]:
    """Return list of {x, y, drill} for MountingHole footprints (mm, KiCad axes)."""
    holes = []
    for fp in board.Footprints():
        lib_id = str(fp.GetFPID().GetLibItemName())
        if "MountingHole" not in lib_id:
            continue
        pos = fp.GetPosition()
        x = pos.x / 1e6
        y = pos.y / 1e6
        # Drill diameter: the central pad has the largest drill (3.2 mm for M3).
        drill = 0.0
        for p in fp.Pads():
            d = p.GetDrillSize().x / 1e6
            if d > drill:
                drill = d
        holes.append({"x": round(x, 3), "y": round(y, 3), "drill": round(drill, 3)})
    return holes


def export_board(name: str, pcb_path: Path) -> dict:
    board = pcbnew.LoadBoard(str(pcb_path))
    x0, x1, y0, y1 = board_outline(board)
    cx = (x0 + x1) / 2.0
    cy = (y0 + y1) / 2.0
    w = x1 - x0
    h = y1 - y0
    parts = []
    for fp in board.Footprints():
        lib_id = str(fp.GetFPID().GetLibItemName())
        ref = fp.Reference().GetText()
        val = fp.Value().GetText()
        # Skip mounting holes (they go in the holes list).
        if "MountingHole" in lib_id:
            continue
        side = "bottom" if is_bottom_side(fp) else "top"
        bx0, bx1, by0, by1 = footprint_bbox(fp)
        # Convert to board-centred CadQuery axes (Y up = -KiCad Y).
        cq_x0 = bx0 - cx
        cq_x1 = bx1 - cx
        cq_y0 = -(by1 - cy)  # flip Y
        cq_y1 = -(by0 - cy)
        h_mm = height_for(lib_id)
        parts.append({
            "ref": ref,
            "value": val,
            "footprint": lib_id,
            "side": side,
            "x0": round(cq_x0, 3),
            "x1": round(cq_x1, 3),
            "y0": round(cq_y0, 3),
            "y1": round(cq_y1, 3),
            "height": h_mm,
            "contact_exempt": any(k in lib_id for k in CONTACT_EXEMPT),
        })
    return {
        "name": name,
        "outline": {
            "width": round(w, 3),
            "height": round(h, 3),
            "x0": round(x0 - cx, 3),
            "x1": round(x1 - cx, 3),
            "y0": round(-(y1 - cy), 3),
            "y1": round(-(y0 - cy), 3),
        },
        "mounting_holes": mounting_holes(board),
        "parts": parts,
    }


def main() -> int:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    boards = {}
    for name, path in BOARDS.items():
        if not path.exists():
            print(f"SKIP {name}: {path} not found", file=sys.stderr)
            continue
        print(f"exporting {name} from {path.name} ...")
        boards[name] = export_board(name, path)
        n = len(boards[name]["parts"])
        print(f"  {n} parts, outline {boards[name]['outline']['width']} x {boards[name]['outline']['height']} mm")
    data = {
        "generated_by": "hardware/eda/export_envelopes.py",
        "axes": "CadQuery (board centre = 0,0; Y up = -KiCad Y)",
        "boards": boards,
    }
    OUT_PATH.write_text(json.dumps(data, indent=2) + "\n")
    print(f"wrote {OUT_PATH} ({len(boards)} boards)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
