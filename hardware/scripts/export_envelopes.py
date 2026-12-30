"""Export real board envelopes from the six RELEASED .kicad_pcb files.

Writes ``mechanical/cad/board_envelopes.json``: per board outline size,
mounting holes (x, y, drill), and every part
{ref, footprint, side, x0, x1, y0, y1, height} in CadQuery axes
(board centre = 0,0; Y up = -KiCad Y).

Heights come from hardware/product/package_heights.yaml; an unknown footprint raises (never guess).
Run in the ``eda`` container: python3 hardware/scripts/export_envelopes.py
"""
from __future__ import annotations

import json
from pathlib import Path

import pcbnew
from boardkit.components import package_heights

ROOT = Path(__file__).resolve().parent.parent.parent
RELEASE_DIR = ROOT / "hardware" / "releases" / "evt-reva"
OUT_PATH = ROOT / "mechanical" / "cad" / "board_envelopes.json"

BRANDS = ("makita_lxt", "milwaukee_m18", "hikoki_multivolt", "dewalt_20v_60v", "dyson_v6_v15")
BOARDS = {
    name: RELEASE_DIR / board / f"{board}.kicad_pcb"
    for name, board in {"base": "cellbridge_base", **{brand: f"adapter_{brand}" for brand in BRANDS}}.items()
}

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
    return float(package_heights()[footprint]["body_max"])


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
            drill = max(drill, d)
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
            raise FileNotFoundError(f"{path} is missing: run `board release` first")
        print(f"exporting {name} from {path.name} ...")
        boards[name] = export_board(name, path)
        n = len(boards[name]["parts"])
        print(f"  {n} parts, outline {boards[name]['outline']['width']} x {boards[name]['outline']['height']} mm")
    data = {
        "generated_by": "hardware/scripts/export_envelopes.py",
        "axes": "CadQuery (board centre = 0,0; Y up = -KiCad Y)",
        "boards": boards,
    }
    OUT_PATH.write_text(json.dumps(data, indent=2) + "\n")
    print(f"wrote {OUT_PATH} ({len(boards)} boards)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
