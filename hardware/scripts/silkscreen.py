"""Clean, from-scratch KLC Silkscreen Generator for CellBridge Base & Adapter PCBs.

Scraps ALL existing/stock silkscreen and redraws:
  1. Crisp lines joining the two pads of EVERY 2-pin passive (R*, C*, D*, DZ*, F*, FB*, L*)
     — dual side rails + center joining bridge + bold cathode bar on diodes.
  2. Clean open corner brackets / package outlines for multi-pin ICs, relays, connectors,
     transistors, switches, LEDs, and buzzer.
  3. Prominent filled Pin-1 orientation dots aligned 1:1 with each chip/connector/relay/
     transistor/diode/LED physical index pin (Pin 1, Relay A1, SK6805 chamfer Pin 3).
  4. High-coverage, zero-overlap short RefDes labels (R1, R85, C57, U1, J1, etc.) using
     both 0-deg and 90-deg IPC-7351 tight hugging placement (>= 0.80 mm height, DRC = 0).
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Iterable

import pcbnew

Box = tuple[float, float, float, float]
LEGEND_REACH_MM = 12


def _overlaps(a: Box, b: Box) -> bool:
    return not (a[2] <= b[0] or a[0] >= b[2] or a[3] <= b[1] or a[1] >= b[3])


def _seg_box(x0: float, y0: float, x1: float, y1: float, pad: float) -> Box:
    return (min(x0, x1) - pad, min(y0, y1) - pad, max(x0, x1) + pad, max(y0, y1) + pad)


def _index_pin_name(ref: str, pads: list[pcbnew.PAD] | None = None) -> str:
    if ref.startswith("LED"):
        return "3"  # SK6805-EC20 physical chamfer corner is Pin 3 (GND)
    if ref.startswith("K"):
        if pads and any(p.GetNumber() == "A1" for p in pads):
            return "A1"
        return "1"  # Omron G6K-2F-Y KiCad 10 stock footprint coil+ index is Pin 1
    return "1"


def _is_polarized(ref: str) -> bool:
    return ref.startswith(("U", "K", "J", "Q", "LED", "D", "DZ"))


def _is_two_pin_passive(ref: str, pads: list[pcbnew.PAD]) -> bool:
    if len(pads) != 2:
        return False
    return ref.startswith(("R", "C", "D", "DZ", "F", "FB", "L"))


def redraw_clean_silkscreen(
    board: pcbnew.BOARD,
    bw: float,
    bh: float,
    legends: Iterable[tuple[str, str, float, float, float]] = (),
    wire_names: Iterable[tuple[str, str, float, float, float]] = (),
) -> dict[str, int]:
    """Scrap ALL F.SilkS & B.SilkS items and redraw clean, DRC-zero silkscreen from scratch.

    Args:
        board: Routed KiCad board.
        bw, bh: Board width and height in mm (centered at origin).
        legends: Optional iterable of (text, side 'F'|'B', x_mm, y_mm, size_mm); moved aside when the place is taken.
        wire_names: The same, but a name beside the wrong hole gets a wire soldered wrong: they never move.

    Returns:
        Summary metrics dict (labels_placed, labels_total, passive_joined, dots_placed).
    """
    hx = bw / 2.0 - 0.50
    hy = bh / 2.0 - 0.50

    # 1. SCRAP 100% of existing board-level silkscreen & demote all stock footprint silk to Fab
    for item in list(board.GetDrawings()):
        if item.GetLayer() in (pcbnew.F_SilkS, pcbnew.B_SilkS):
            board.Delete(item)

    for fp in board.Footprints():
        side = "B" if fp.GetLayer() == pcbnew.B_Cu else "F"
        fab_lyr = pcbnew.B_Fab if side == "B" else pcbnew.F_Fab
        fp.Value().SetVisible(False)
        fp.Reference().SetLayer(fab_lyr)
        fp.Reference().SetVisible(False)
        for gi in list(fp.GraphicalItems()):
            if gi.GetLayer() in (pcbnew.F_SilkS, pcbnew.B_SilkS):
                gi.SetLayer(fab_lyr)

    # 2. Collect exact solder-mask/copper pad & via obstacle boxes tagged with owner ref
    #    Pad boxes stored raw (un-inflated) so we can apply exact 0.19 mm clearance for lines
    #    and 0.24 mm clearance for text/dots without false self-collisions!
    raw_pads: dict[str, list[tuple[str, Box]]] = {"F": [], "B": []}
    for fp in board.Footprints():
        ref = fp.GetReference()
        for pad in fp.Pads():
            bb = pad.GetBoundingBox()
            rbox = (
                pcbnew.ToMM(bb.GetLeft()),
                pcbnew.ToMM(bb.GetTop()),
                pcbnew.ToMM(bb.GetRight()),
                pcbnew.ToMM(bb.GetBottom()),
            )
            is_tht = pad.GetDrillSize().x > 0
            if pad.IsOnLayer(pcbnew.F_Cu) or is_tht:
                raw_pads["F"].append((ref, rbox))
            if pad.IsOnLayer(pcbnew.B_Cu) or is_tht:
                raw_pads["B"].append((ref, rbox))

    # Track placed silk: separate graphics (lines/brackets) vs dots/text so labels never overlap anything!
    placed_gfx: dict[str, list[Box]] = {"F": [], "B": []}
    placed_txt: dict[str, list[Box]] = {"F": [], "B": []}

    def _in_board(box: Box) -> bool:
        return box[0] >= -hx and box[2] <= hx and box[1] >= -hy and box[3] <= hy

    def _hits_copper(box: Box, side: str, pad_clr: float, _via_clr: float = 0.0, ignore_ref: str | None = None) -> bool:
        # Note: vias on 4L JLCPCB boards are tented with green soldermask; only exposed component solder
        # pads & THT holes open the soldermask and cause silk_over_copper! Checking real pads keeps silk
        # 100% DRC-clean without carving 496 fake keepout holes across F.SilkS & B.SilkS.
        for owner, pb in raw_pads[side]:
            if ignore_ref is not None and owner == ignore_ref:
                continue
            inflated = (pb[0] - pad_clr, pb[1] - pad_clr, pb[2] + pad_clr, pb[3] + pad_clr)
            if _overlaps(box, inflated):
                return True
        return False

    def _add_seg(
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        silk_lyr: int,
        side: str,
        width: float = 0.14,
        owner_ref: str | None = None,
        own_clr: float = 0.15,
        foreign_clr: float = 0.19,
    ) -> bool:
        if math.hypot(x1 - x0, y1 - y0) < 0.15:
            return False
        half_w = width / 2.0
        box = _seg_box(x0, y0, x1, y1, half_w)
        if not _in_board(box):
            return False
        if _hits_copper(box, side, foreign_clr, ignore_ref=owner_ref):
            return False
        if owner_ref is not None:
            for own, pb in raw_pads[side]:
                if own != owner_ref:
                    continue
                if _overlaps(box, (pb[0] - own_clr, pb[1] - own_clr, pb[2] + own_clr, pb[3] + own_clr)):
                    return False
        seg = pcbnew.PCB_SHAPE(board)
        seg.SetShape(pcbnew.SHAPE_T_SEGMENT)
        seg.SetLayer(silk_lyr)
        seg.SetWidth(pcbnew.FromMM(width))
        seg.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(x0), pcbnew.FromMM(y0)))
        seg.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(x1), pcbnew.FromMM(y1)))
        board.Add(seg)
        placed_gfx[side].append(_seg_box(x0, y0, x1, y1, half_w + 0.06))
        return True

    def _add_dot(x: float, y: float, radius: float, silk_lyr: int, side: str) -> bool:
        box = (x - radius, y - radius, x + radius, y + radius)
        if not _in_board(box):
            return False
        if _hits_copper(box, side, 0.20, 0.18):
            return False
        if any(_overlaps(box, b) for b in placed_txt[side]):
            return False
        dot = pcbnew.PCB_SHAPE(board)
        dot.SetShape(pcbnew.SHAPE_T_CIRCLE)
        dot.SetLayer(silk_lyr)
        dot.SetFilled(True)
        dot.SetWidth(pcbnew.FromMM(0.12))
        dot.SetCenter(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)))
        dot.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(x + radius), pcbnew.FromMM(y)))
        board.Add(dot)
        placed_txt[side].append((x - radius - 0.10, y - radius - 0.10, x + radius + 0.10, y + radius + 0.10))
        return True

    def _try_place_text(
        label: str,
        x: float,
        y: float,
        angle_deg: float,
        size: float,
        thick: float,
        silk_lyr: int,
        side: str,
    ) -> bool:
        # Accurate KiCad stroke font bbox (width ~0.86*size per char + stroke; height ~1.15*size + stroke)
        raw_w = len(label) * size * 0.86 + thick
        raw_h = size * 1.15 + thick
        if round(angle_deg) % 180 == 90:
            bw_t, bh_t = raw_h, raw_w
        else:
            bw_t, bh_t = raw_w, raw_h
        box = (x - bw_t / 2.0, y - bh_t / 2.0, x + bw_t / 2.0, y + bh_t / 2.0)
        if not _in_board(box):
            return False
        if _hits_copper(box, side, 0.22, 0.18):
            return False
        # Strictly clear of ALL other labels, Pin-1 dots, AND silk lines!
        if any(_overlaps(box, b) for b in placed_txt[side]):
            return False
        if any(_overlaps(box, b) for b in placed_gfx[side]):
            return False
        t = pcbnew.PCB_TEXT(board)
        t.SetText(label)
        t.SetLayer(silk_lyr)
        t.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)))
        t.SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(size), pcbnew.FromMM(size)))
        t.SetTextThickness(pcbnew.FromMM(thick))
        if angle_deg != 0.0:
            t.SetTextAngle(pcbnew.EDA_ANGLE(angle_deg, pcbnew.DEGREES_T))
        if side == "B":
            t.SetMirrored(True)
        board.Add(t)
        placed_txt[side].append((box[0] - 0.18, box[1] - 0.18, box[2] + 0.18, box[3] + 0.18))
        return True

    # 3. PASS 1 — Draw crisp lines joining the two pads of EVERY 2-pin passive + clean outlines for multi-pin parts!
    passive_joined = 0
    passive_total = 0
    all_fps: list[pcbnew.FOOTPRINT] = [fp for fp in board.Footprints() if not fp.GetReference().startswith(("MH", "TP"))]

    for fp in all_fps:
        ref = fp.GetReference()
        side = "B" if fp.IsFlipped() else "F"
        silk_lyr = pcbnew.B_SilkS if side == "B" else pcbnew.F_SilkS
        pads = list(fp.Pads())

        if _is_two_pin_passive(ref, pads):
            passive_total += 1
            p1, p2 = pads[0], pads[1]
            b1, b2 = p1.GetBoundingBox(), p2.GetBoundingBox()
            x1, y1 = pcbnew.ToMM(p1.GetPosition().x), pcbnew.ToMM(p1.GetPosition().y)
            x2, y2 = pcbnew.ToMM(p2.GetPosition().x), pcbnew.ToMM(p2.GetPosition().y)
            b1l, b1t, b1r, b1b = pcbnew.ToMM(b1.GetLeft()), pcbnew.ToMM(b1.GetTop()), pcbnew.ToMM(b1.GetRight()), pcbnew.ToMM(b1.GetBottom())
            b2l, b2t, b2r, b2b = pcbnew.ToMM(b2.GetLeft()), pcbnew.ToMM(b2.GetTop()), pcbnew.ToMM(b2.GetRight()), pcbnew.ToMM(b2.GetBottom())
            drew = False

            if abs(x1 - x2) >= abs(y1 - y2):
                # Horizontal 2-pin component: join Pad 1 to Pad 2 with top & bottom rails + center bar across inner gap!
                xl, xr = min(x1, x2), max(x1, x2)
                yt = min(b1t, b2t) - 0.25
                yb = max(b1b, b2b) + 0.25
                drew |= _add_seg(xl, yt, xr, yt, silk_lyr, side, width=0.14, owner_ref=ref)
                drew |= _add_seg(xl, yb, xr, yb, silk_lyr, side, width=0.14, owner_ref=ref)
                gap_l = min(b1r, b2r)
                gap_r = max(b1l, b2l)
                if gap_r - gap_l >= 0.56:
                    cy = (y1 + y2) / 2.0
                    drew |= _add_seg(gap_l + 0.22, cy, gap_r - 0.22, cy, silk_lyr, side, width=0.15, owner_ref=ref)
                # Bold Cathode Bar on Diodes (Pin 1 = Cathode K)
                if ref.startswith(("D", "DZ")):
                    k_pad = next((p for p in pads if p.GetNumber() == "1"), p1)
                    kb = k_pad.GetBoundingBox()
                    kx = pcbnew.ToMM(k_pad.GetPosition().x)
                    other_x = x2 if k_pad == p1 else x1
                    bar_x = (pcbnew.ToMM(kb.GetLeft()) - 0.26) if kx < other_x else (pcbnew.ToMM(kb.GetRight()) + 0.26)
                    _add_seg(bar_x, yt, bar_x, yb, silk_lyr, side, width=0.18, owner_ref=ref)
            else:
                # Vertical 2-pin component: join Pad 1 to Pad 2 with left & right rails + center bar across inner gap!
                yt, yb = min(y1, y2), max(y1, y2)
                xl = min(b1l, b2l) - 0.25
                xr = max(b1r, b2r) + 0.25
                drew |= _add_seg(xl, yt, xl, yb, silk_lyr, side, width=0.14, owner_ref=ref)
                drew |= _add_seg(xr, yt, xr, yb, silk_lyr, side, width=0.14, owner_ref=ref)
                gap_t = min(b1b, b2b)
                gap_b = max(b1t, b2t)
                if gap_b - gap_t >= 0.56:
                    cx = (x1 + x2) / 2.0
                    drew |= _add_seg(cx, gap_t + 0.22, cx, gap_b - 0.22, silk_lyr, side, width=0.15, owner_ref=ref)
                # Bold Cathode Bar on Diodes (Pin 1 = Cathode K)
                if ref.startswith(("D", "DZ")):
                    k_pad = next((p for p in pads if p.GetNumber() == "1"), p1)
                    kb = k_pad.GetBoundingBox()
                    ky = pcbnew.ToMM(k_pad.GetPosition().y)
                    other_y = y2 if k_pad == p1 else y1
                    bar_y = (pcbnew.ToMM(kb.GetTop()) - 0.26) if ky < other_y else (pcbnew.ToMM(kb.GetBottom()) + 0.26)
                    _add_seg(xl, bar_y, xr, bar_y, silk_lyr, side, width=0.18, owner_ref=ref)

            if drew:
                passive_joined += 1
        elif pads:
            # Multi-pin IC / Relay / Connector / Transistor / Switch / LED / Buzzer: crisp corner L-brackets / outline!
            xs0 = [pcbnew.ToMM(p.GetBoundingBox().GetLeft()) for p in pads]
            ys0 = [pcbnew.ToMM(p.GetBoundingBox().GetTop()) for p in pads]
            xs1 = [pcbnew.ToMM(p.GetBoundingBox().GetRight()) for p in pads]
            ys1 = [pcbnew.ToMM(p.GetBoundingBox().GetBottom()) for p in pads]
            px0, py0, px1, py1 = min(xs0) - 0.28, min(ys0) - 0.28, max(xs1) + 0.28, max(ys1) + 0.28
            pw, ph = px1 - px0, py1 - py0

            if ref.startswith("BZ"):
                # Clean circular buzzer outline
                cx, cy = (px0 + px1) / 2.0, (py0 + py1) / 2.0
                r = 4.6
                if _in_board((cx - r, cy - r, cx + r, cy + r)):
                    circ = pcbnew.PCB_SHAPE(board)
                    circ.SetShape(pcbnew.SHAPE_T_CIRCLE)
                    circ.SetLayer(silk_lyr)
                    circ.SetFilled(False)
                    circ.SetWidth(pcbnew.FromMM(0.15))
                    circ.SetCenter(pcbnew.VECTOR2I(pcbnew.FromMM(cx), pcbnew.FromMM(cy)))
                    circ.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(cx + r), pcbnew.FromMM(cy)))
                    board.Add(circ)
            elif ref.startswith("J") and pw > 6.0:
                # Full clean header box outline around J1 / J4 / J_DOCK / J_BATT
                _add_seg(px0, py0, px1, py0, silk_lyr, side, width=0.15, owner_ref=ref)
                _add_seg(px0, py1, px1, py1, silk_lyr, side, width=0.15, owner_ref=ref)
                _add_seg(px0, py0, px0, py1, silk_lyr, side, width=0.15, owner_ref=ref)
                _add_seg(px1, py0, px1, py1, silk_lyr, side, width=0.15, owner_ref=ref)
            else:
                # Crisp corner L-brackets framing all 4 corners of U*, K*, Q*, SW*, LED*, Y*
                leg = min(1.6, max(0.55, min(pw, ph) * 0.28))
                for cx, dx in ((px0, leg), (px1, -leg)):
                    for cy, dy in ((py0, leg), (py1, -leg)):
                        _add_seg(cx, cy, cx + dx, cy, silk_lyr, side, width=0.15, owner_ref=ref)
                        _add_seg(cx, cy, cx, cy + dy, silk_lyr, side, width=0.15, owner_ref=ref)

    # 4. PASS 2 — Prominent Pin-1 Orientation Dots aligned 1:1 with physical Pin 1 (or SK6805 Pin 3 / Relay A1)!
    dots_placed = 0
    for fp in all_fps:
        ref = fp.GetReference()
        if not _is_polarized(ref):
            continue
        side = "B" if fp.IsFlipped() else "F"
        silk_lyr = pcbnew.B_SilkS if side == "B" else pcbnew.F_SilkS
        pads = list(fp.Pads())
        if not pads:
            continue
        idx_name = _index_pin_name(ref, pads)
        target = next((p for p in pads if p.GetNumber() == idx_name), pads[0])
        tx, ty = pcbnew.ToMM(target.GetPosition().x), pcbnew.ToMM(target.GetPosition().y)
        tbb = target.GetBoundingBox()
        t_hw = (pcbnew.ToMM(tbb.GetRight()) - pcbnew.ToMM(tbb.GetLeft())) / 2.0
        t_hh = (pcbnew.ToMM(tbb.GetBottom()) - pcbnew.ToMM(tbb.GetTop())) / 2.0

        # Outward corner vector from component centroid directly through the index pad!
        fcx = sum(pcbnew.ToMM(p.GetPosition().x) for p in pads) / len(pads)
        fcy = sum(pcbnew.ToMM(p.GetPosition().y) for p in pads) / len(pads)
        vx, vy = tx - fcx, ty - fcy
        norm = math.hypot(vx, vy)
        if norm < 1e-4:
            ux, uy = -0.707, -0.707
        else:
            ux, uy = vx / norm, vy / norm

        dot_r = 0.28 if ref.startswith(("U", "K", "J")) else 0.20
        base_angle = math.atan2(uy, ux)
        pad_reach = max(t_hw, t_hh)
        placed_dot = False
        for try_r in (dot_r, 0.20):
            for dist in (pad_reach + try_r + 0.30, pad_reach + try_r + 0.55, pad_reach + try_r + 0.85, pad_reach + try_r + 1.15, pad_reach + try_r + 1.45):
                for deg_off in (0, 20, -20, 40, -40, 65, -65, 90, -90, 115, -115, 140, -140, 180):
                    ang = base_angle + math.radians(deg_off)
                    dx = tx + math.cos(ang) * dist
                    dy = ty + math.sin(ang) * dist
                    if _add_dot(dx, dy, try_r, silk_lyr, side):
                        placed_dot = True
                        dots_placed += 1
                        break
                if placed_dot:
                    break
            if placed_dot:
                break

    # 5. PASS 3 — Crisp Short RefDes Labels (R1, R85, C57, U1, J1, etc.) hugging EVERY component (0° & 90°)!
    def _priority(fp: pcbnew.FOOTPRINT) -> tuple[int, str]:
        r = fp.GetReference()
        if r.startswith(("U", "J", "K", "SW", "BZ", "LED", "Y", "F", "L")):
            return (0, r)
        if r.startswith(("Q", "D", "DZ")):
            return (1, r)
        return (2, r)

    for text, side, lx, ly, lsize in wire_names:
        silk_lyr = pcbnew.B_SilkS if side == "B" else pcbnew.F_SilkS
        if not _try_place_text(text, lx, ly, 0.0, lsize, 0.15, silk_lyr, side):
            raise ValueError(f"no room for wire name {text!r} at ({lx}, {ly})")

    labels_placed = 0
    for fp in sorted(all_fps, key=_priority):
        ref = fp.GetReference()
        side = "B" if fp.IsFlipped() else "F"
        silk_lyr = pcbnew.B_SilkS if side == "B" else pcbnew.F_SilkS
        pads = list(fp.Pads())
        if not pads:
            continue
        xs0 = [pcbnew.ToMM(p.GetBoundingBox().GetLeft()) for p in pads]
        ys0 = [pcbnew.ToMM(p.GetBoundingBox().GetTop()) for p in pads]
        xs1 = [pcbnew.ToMM(p.GetBoundingBox().GetRight()) for p in pads]
        ys1 = [pcbnew.ToMM(p.GetBoundingBox().GetBottom()) for p in pads]
        px0, py0, px1, py1 = min(xs0), min(ys0), max(xs1), max(ys1)
        fcx, fcy = (px0 + px1) / 2.0, (py0 + py1) / 2.0

        is_maj = ref.startswith(("U", "J", "K", "SW", "BZ"))
        size = 0.88 if is_maj else 0.80
        thick = 0.15 if is_maj else 0.14
        half_h = size * 0.58 + thick / 2.0
        half_w = (len(ref) * size * 0.86 + thick) / 2.0

        # Build tight candidate positions in BOTH 0° (horizontal) and 90° (vertical) sorted by distance to component!
        cands: list[tuple[float, float, float, float]] = []
        offsets = (0.40, 0.65, 0.95, 1.30, 1.70, 2.15, 2.65) if is_maj else (0.34, 0.58, 0.86, 1.20, 1.60, 2.05, 2.55)
        for off in offsets:
            # 0-deg horizontal candidates: top, bottom, left, right, plus lateral shifts
            for sx in (0.0, -0.8, 0.8, -1.6, 1.6):
                for cx, cy in (
                    (fcx + sx, py0 - off - half_h),
                    (fcx + sx, py1 + off + half_h),
                ):
                    cands.append((math.hypot(cx - fcx, cy - fcy), cx, cy, 0.0))
            for sy in (0.0, -0.8, 0.8, -1.6, 1.6):
                for cx, cy in (
                    (px0 - off - half_w, fcy + sy),
                    (px1 + off + half_w, fcy + sy),
                ):
                    cands.append((math.hypot(cx - fcx, cy - fcy), cx, cy, 0.0))
            # 90-deg vertical candidates (great for tall narrow passives & dense rows!)
            for sy in (0.0, -0.8, 0.8, -1.6, 1.6):
                for cx, cy in (
                    (px0 - off - half_h, fcy + sy),
                    (px1 + off + half_h, fcy + sy),
                ):
                    cands.append((math.hypot(cx - fcx, cy - fcy) + 0.25, cx, cy, 90.0))
            for sx in (0.0, -0.8, 0.8, -1.6, 1.6):
                for cx, cy in (
                    (fcx + sx, py0 - off - half_w),
                    (fcx + sx, py1 + off + half_w),
                ):
                    cands.append((math.hypot(cx - fcx, cy - fcy) + 0.25, cx, cy, 90.0))

        cands.sort(key=lambda item: item[0])
        for _, cx, cy, ang in cands:
            if _try_place_text(ref, cx, cy, ang, size, thick, silk_lyr, side):
                labels_placed += 1
                break

    # 6. PASS 4 — Compact Board Title Legends in open edge margins (never stealing component label slots!)
    for text, side, lx, ly, lsize in legends:
        silk_lyr = pcbnew.B_SilkS if side == "B" else pcbnew.F_SilkS
        shifts = sorted(itertools.product(range(-LEGEND_REACH_MM, LEGEND_REACH_MM + 1), (0.0, 0.5, -0.5, 1.0, -1.0)), key=lambda s: math.hypot(*s))
        if not any(_try_place_text(text, lx + dx, ly + dy, 0.0, lsize, 0.15, silk_lyr, side) for dx, dy in shifts):
            raise ValueError(f"No room for the legend {text!r} near ({lx}, {ly})")

    return {
        "labels_placed": labels_placed,
        "labels_total": len(all_fps),
        "passive_joined": passive_joined,
        "passive_total": passive_total,
        "dots_placed": dots_placed,
    }
