"""Deterministic 2-Stage Google OR-Tools CP-SAT PCB Component Placer.

Computes exact pad-envelope bounding boxes (handling Pin-1-origin connectors cleanly)
and runs 2-stage CP-SAT AddNoOverlap2D + L1 Manhattan HPWL optimization across F.Cu & B.Cu.
"""

from __future__ import annotations

from typing import Any

import pcbnew
from ortools.sat.python import cp_model

GRID_MM = 0.50
SCALE = int(round(1.0 / GRID_MM))


def _to_grid(val_mm: float) -> int:
    return int(round(val_mm * SCALE))


def _fp_pad_box_rel_mm(fp: pcbnew.FOOTPRINT, margin_mm: float = 0.35) -> tuple[float, float, float, float]:
    """Return (dx_min, dy_min, width, height) covering ALL pads, CrtYd courtyards, and footprint zones."""
    pos = fp.GetPosition()
    ox, oy = pcbnew.ToMM(pos.x), pcbnew.ToMM(pos.y)
    xs0, ys0, xs1, ys1 = [], [], [], []
    for pad in fp.Pads():
        bb = pad.GetBoundingBox()
        xs0.append(pcbnew.ToMM(bb.GetLeft()) - ox)
        ys0.append(pcbnew.ToMM(bb.GetTop()) - oy)
        xs1.append(pcbnew.ToMM(bb.GetRight()) - ox)
        ys1.append(pcbnew.ToMM(bb.GetBottom()) - oy)
    for item in fp.GraphicalItems():
        if item.GetLayer() in (pcbnew.F_CrtYd, pcbnew.B_CrtYd):
            bb = item.GetBoundingBox()
            xs0.append(pcbnew.ToMM(bb.GetLeft()) - ox)
            ys0.append(pcbnew.ToMM(bb.GetTop()) - oy)
            xs1.append(pcbnew.ToMM(bb.GetRight()) - ox)
            ys1.append(pcbnew.ToMM(bb.GetBottom()) - oy)
    for z in fp.Zones():
        bb = z.GetBoundingBox()
        xs0.append(pcbnew.ToMM(bb.GetLeft()) - ox)
        ys0.append(pcbnew.ToMM(bb.GetTop()) - oy)
        xs1.append(pcbnew.ToMM(bb.GetRight()) - ox)
        ys1.append(pcbnew.ToMM(bb.GetBottom()) - oy)
    if not xs0:
        return (-1.0, -1.0, 2.0, 2.0)
    x0 = min(xs0) - margin_mm
    y0 = min(ys0) - margin_mm
    x1 = max(xs1) + margin_mm
    y1 = max(ys1) + margin_mm
    return (x0, y0, max(x1 - x0, 1.5), max(y1 - y0, 1.5))


def _is_tht(fp: pcbnew.FOOTPRINT) -> bool:
    return any(p.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH) for p in fp.Pads())


def _is_macro(ref: str, fp: pcbnew.FOOTPRINT) -> bool:
    if ref.startswith(("U", "K", "L", "Y", "F", "J", "BZ", "SW", "LED", "MH")):
        return True
    if ref in {"Q1", "Q_LOAD", "D1", "D4", "R_SHUNT", "R_LD1", "R_LD2", "R_LD3", "R_LD4", "R_WAKE_LIM"}:
        return True
    _, _, w, h = _fp_pad_box_rel_mm(fp, margin_mm=0.0)
    return max(w, h) >= 4.5


def _net_graph(board: pcbnew.BOARD) -> dict[str, set[str]]:
    skip = {"", "GND", "P3V3_MCU", "P3V3_MAIN", "P5V_MAIN", "VIN_BUS"}
    nets: dict[str, set[str]] = {}
    for fp in board.Footprints():
        ref = fp.GetReference()
        for pad in fp.Pads():
            n = pad.GetNetname()
            if n and n not in skip:
                nets.setdefault(n, set()).add(ref)
    return nets


def place_board_cpsat(board: pcbnew.BOARD, zones_cfg: dict[str, Any]) -> dict[str, tuple[float, float, float, str]]:
    bw = float(zones_cfg["board"]["width_mm"])
    bh = float(zones_cfg["board"]["height_mm"])
    margin = float(zones_cfg["board"].get("edge_margin_mm", 1.5))

    xmin_g = _to_grid(-bw / 2.0 + margin)
    xmax_g = _to_grid(bw / 2.0 - margin)
    ymin_g = _to_grid(-bh / 2.0 + margin)
    ymax_g = _to_grid(bh / 2.0 - margin)

    fps = {fp.GetReference(): fp for fp in board.Footprints()}
    anchors: dict[str, dict[str, Any]] = zones_cfg.get("anchors", {})

    ref_zone: dict[str, tuple[float, float, float, float]] = {}
    for zcfg in zones_cfg.get("zones", {}).values():
        box = tuple(float(v) for v in zcfg["box"])
        for r in zcfg.get("refs", []):
            ref_zone[r] = box

    placed: dict[str, tuple[float, float, float, str]] = {}

    for ref, acfg in anchors.items():
        if ref not in fps:
            continue
        fp = fps[ref]
        x, y = float(acfg["x"]), float(acfg["y"])
        rot = float(acfg.get("rot", 0.0))
        side = str(acfg.get("side", "F"))
        if side == "B" and not fp.IsFlipped():
            fp.Flip(fp.GetPosition(), False)
        fp.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)))
        fp.SetOrientationDegrees(rot)
        placed[ref] = (x, y, rot, side)

    f_fixed: list[tuple[int, int, int, int]] = []
    b_fixed: list[tuple[int, int, int, int]] = []

    def _record_obstacle(ref: str, x_mm: float, y_mm: float, side: str, extra_pad: float = 0.50) -> None:
        fp = fps[ref]
        dx0, dy0, w, h = _fp_pad_box_rel_mm(fp, margin_mm=extra_pad)
        # Expand U2 upward by 5.5 mm to protect PCB antenna keepout on all layers
        if ref == "U2":
            dy0 -= 5.5
            h += 5.5
        gx0 = _to_grid(x_mm + dx0)
        gy0 = _to_grid(y_mm + dy0)
        gw = max(2, _to_grid(w))
        gh = max(2, _to_grid(h))
        if side == "F":
            f_fixed.append((gx0, gy0, gw, gh))
            if _is_tht(fp) or ref in {"U2", "MH1", "MH2", "MH3", "MH4"}:
                b_fixed.append((gx0, gy0, gw, gh))
        else:
            b_fixed.append((gx0, gy0, gw, gh))
            if _is_tht(fp):
                f_fixed.append((gx0, gy0, gw, gh))

    for ref, (x, y, _, side) in placed.items():
        _record_obstacle(ref, x, y, side, extra_pad=0.55)

    net_graph = _net_graph(board)

    # =========================================================================
    # STAGE 1: Macro placement on F.Cu
    # =========================================================================
    macros = sorted(r for r, fp in fps.items() if r not in placed and _is_macro(r, fp))
    m1 = cp_model.CpModel()
    x_iv1: list[cp_model.IntervalVar] = []
    y_iv1: list[cp_model.IntervalVar] = []
    for idx, (ox, oy, ow, oh) in enumerate(f_fixed):
        x_iv1.append(m1.NewFixedSizeIntervalVar(ox, ow, f"fx_{idx}"))
        y_iv1.append(m1.NewFixedSizeIntervalVar(oy, oh, f"fy_{idx}"))

    m1_vx: dict[str, cp_model.IntVar] = {}
    m1_vy: dict[str, cp_model.IntVar] = {}
    m1_cx: dict[str, cp_model.IntVar] = {}
    m1_cy: dict[str, cp_model.IntVar] = {}
    m1_rel: dict[str, tuple[float, float, float, float]] = {}
    zone_terms: list[cp_model.LinearExpr] = []

    for ref in macros:
        fp = fps[ref]
        fp.SetOrientationDegrees(0.0)
        dx0, dy0, w, h = _fp_pad_box_rel_mm(fp, margin_mm=0.60)
        m1_rel[ref] = (dx0, dy0, w, h)
        gw, gh = max(2, _to_grid(w)), max(2, _to_grid(h))
        vx = m1.NewIntVar(xmin_g, xmax_g - gw, f"x_{ref}")
        vy = m1.NewIntVar(ymin_g, ymax_g - gh, f"y_{ref}")
        x_iv1.append(m1.NewIntervalVar(vx, gw, vx + gw, f"ix_{ref}"))
        y_iv1.append(m1.NewIntervalVar(vy, gh, vy + gh, f"iy_{ref}"))
        m1_vx[ref] = vx
        m1_vy[ref] = vy
        cx = vx + gw // 2
        cy = vy + gh // 2
        m1_cx[ref] = cx
        m1_cy[ref] = cy
        if ref in ref_zone:
            zx0, zy0, zx1, zy1 = ref_zone[ref]
            tcx, tcy = _to_grid((zx0 + zx1) / 2.0), _to_grid((zy0 + zy1) / 2.0)
            zdx = m1.NewIntVar(0, xmax_g - xmin_g + 40, f"zdx_{ref}")
            zdy = m1.NewIntVar(0, ymax_g - ymin_g + 40, f"zdy_{ref}")
            m1.AddAbsEquality(zdx, cx - tcx)
            m1.AddAbsEquality(zdy, cy - tcy)
            zone_terms.append(2 * (zdx + zdy))

    m1.AddNoOverlap2D(x_iv1, y_iv1)

    obj_terms: list[cp_model.LinearExpr] = []
    for nname, members in net_graph.items():
        mems = sorted(r for r in members if r in m1_cx or r in placed)
        if len(mems) < 2 or len(mems) > 12:
            continue
        for i in range(len(mems) - 1):
            a, b = mems[i], mems[i + 1]
            if a in placed and b in placed:
                continue
            ax = _to_grid(placed[a][0]) if a in placed else m1_cx[a]
            ay = _to_grid(placed[a][1]) if a in placed else m1_cy[a]
            bx = _to_grid(placed[b][0]) if b in placed else m1_cx[b]
            by = _to_grid(placed[b][1]) if b in placed else m1_cy[b]
            dx = m1.NewIntVar(0, xmax_g - xmin_g + 40, f"dx_{nname}_{i}")
            dy = m1.NewIntVar(0, ymax_g - ymin_g + 40, f"dy_{nname}_{i}")
            m1.AddAbsEquality(dx, ax - bx)
            m1.AddAbsEquality(dy, ay - by)
            obj_terms.append(dx + dy)

    if obj_terms or zone_terms:
        m1.Minimize(sum(obj_terms) + sum(zone_terms))

    solver1 = cp_model.CpSolver()
    solver1.parameters.max_time_in_seconds = 20.0
    solver1.parameters.num_search_workers = 8
    solver1.parameters.random_seed = 42
    st1 = solver1.Solve(m1)
    assert st1 in (cp_model.OPTIMAL, cp_model.FEASIBLE), f"CP-SAT Stage 1 infeasible: {st1}"

    for ref in macros:
        dx0, dy0, w, h = m1_rel[ref]
        gx = solver1.Value(m1_vx[ref])
        gy = solver1.Value(m1_vy[ref])
        gw, gh = max(2, _to_grid(w)), max(2, _to_grid(h))
        x_mm = gx * GRID_MM - dx0
        y_mm = gy * GRID_MM - dy0
        fp = fps[ref]
        fp.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x_mm), pcbnew.FromMM(y_mm)))
        fp.SetOrientationDegrees(0.0)
        placed[ref] = (x_mm, y_mm, 0.0, "F")
        # Record EXACT Stage-1 integer box into f_fixed (guaranteed 0 overlap!)
        f_fixed.append((gx, gy, gw, gh))
        # Give LQFP-100 U1 a clear via-fanout footprint on B.Cu (exact Stage-1 box -> zero overlap!)
        if _is_tht(fp) or ref == "U1":
            b_fixed.append((gx, gy, gw, gh))

    # =========================================================================
    # STAGE 2: Batched passives & SOT-23 placement across F.Cu & B.Cu
    # =========================================================================
    rest = sorted(r for r in fps if r not in placed)
    targets: dict[str, tuple[float, float]] = {}
    for ref in rest:
        nbr_pts: list[tuple[float, float]] = []
        fp = fps[ref]
        for pad in fp.Pads():
            n = pad.GetNetname()
            for peer in net_graph.get(n, ()):
                if peer in placed:
                    nbr_pts.append((placed[peer][0], placed[peer][1]))
        if nbr_pts:
            targets[ref] = (sum(p[0] for p in nbr_pts) / len(nbr_pts), sum(p[1] for p in nbr_pts) / len(nbr_pts))
        else:
            targets[ref] = (0.0, 0.0)

    # Place all small 0805/1206 passives & SOT-23 FETs cleanly on B.Cu (leaving wide F.Cu routing lanes around ICs/relays!)
    b_refs = list(rest)
    f_refs = []

    for side_label, side_refs, fixed_obs in [("B", b_refs, b_fixed), ("F", f_refs, f_fixed)]:
        if not side_refs:
            continue
        m2 = cp_model.CpModel()
        xiv: list[cp_model.IntervalVar] = []
        yiv: list[cp_model.IntervalVar] = []
        for idx, (ox, oy, ow, oh) in enumerate(fixed_obs):
            xiv.append(m2.NewFixedSizeIntervalVar(ox, ow, f"obsx_{side_label}_{idx}"))
            yiv.append(m2.NewFixedSizeIntervalVar(oy, oh, f"obsy_{side_label}_{idx}"))

        vxs: dict[str, cp_model.IntVar] = {}
        vys: dict[str, cp_model.IntVar] = {}
        rels2: dict[str, tuple[float, float, float, float]] = {}
        objs2: list[cp_model.LinearExpr] = []
        for ref in side_refs:
            fp = fps[ref]
            if side_label == "B" and not fp.IsFlipped():
                fp.Flip(fp.GetPosition(), False)
            fp.SetOrientationDegrees(180.0 if side_label == "B" else 0.0)
            dx0, dy0, w, h = _fp_pad_box_rel_mm(fp, margin_mm=0.40)
            rels2[ref] = (dx0, dy0, w, h)
            gw, gh = max(2, _to_grid(w)), max(2, _to_grid(h))
            vx = m2.NewIntVar(xmin_g, xmax_g - gw, f"x2_{ref}")
            vy = m2.NewIntVar(ymin_g, ymax_g - gh, f"y2_{ref}")
            xiv.append(m2.NewIntervalVar(vx, gw, vx + gw, f"ix2_{ref}"))
            yiv.append(m2.NewIntervalVar(vy, gh, vy + gh, f"iy2_{ref}"))
            vxs[ref] = vx
            vys[ref] = vy
            cx = vx + gw // 2
            cy = vy + gh // 2
            tx_g, ty_g = _to_grid(targets[ref][0]), _to_grid(targets[ref][1])
            dx = m2.NewIntVar(0, xmax_g - xmin_g + 40, f"d2x_{ref}")
            dy = m2.NewIntVar(0, ymax_g - ymin_g + 40, f"d2y_{ref}")
            m2.AddAbsEquality(dx, cx - tx_g)
            m2.AddAbsEquality(dy, cy - ty_g)
            objs2.append(dx + dy)

        m2.AddNoOverlap2D(xiv, yiv)
        m2.Minimize(sum(objs2))

        solver2 = cp_model.CpSolver()
        solver2.parameters.max_time_in_seconds = 30.0
        solver2.parameters.num_search_workers = 8
        solver2.parameters.random_seed = 42
        st2 = solver2.Solve(m2)
        assert st2 in (cp_model.OPTIMAL, cp_model.FEASIBLE), f"CP-SAT Stage 2 ({side_label}) infeasible: {st2}"

        for ref in side_refs:
            dx0, dy0, _, _ = rels2[ref]
            x_mm = solver2.Value(vxs[ref]) * GRID_MM - dx0
            y_mm = solver2.Value(vys[ref]) * GRID_MM - dy0
            fp = fps[ref]
            fp.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x_mm), pcbnew.FromMM(y_mm)))
            placed[ref] = (x_mm, y_mm, 0.0, side_label)

    return placed
