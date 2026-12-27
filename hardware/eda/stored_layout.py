#!/usr/bin/env python3
"""Apply a committed frozen layout (.kicad_pcb) onto a freshly generated board.

Shared by build_pcb.py (base board) and build_adapters_pcb.py (5 adapters):
placement and copper come from the stored file; the circuit comes from the
netlist-driven build. A stored board whose parts or pad nets differ from the
generated circuit is an error, never a silent fallback to a new routing.
"""

from __future__ import annotations

from pathlib import Path

import pcbnew


def apply_stored_layout(board: pcbnew.BOARD, path: Path) -> bool:
    """Copy placement + tracks + zones from ``path`` into ``board``.

    Returns False when no stored layout exists (caller may then route).
    Raises RuntimeError when the stored layout's pad nets differ from the
    circuit already loaded on ``board``.
    """
    if not path.exists():
        return False
    stored = pcbnew.LoadBoard(str(path))

    def pad_nets(b: pcbnew.BOARD) -> dict[str, list[tuple[str, str]]]:
        return {
            fp.GetReference(): sorted((p.GetNumber(), p.GetNetname()) for p in fp.Pads() if p.GetNumber())
            for fp in b.Footprints()
        }

    want, have = pad_nets(board), pad_nets(stored)
    differs = sorted(r for r in want.keys() | have.keys() if want.get(r) != have.get(r))
    if differs:
        raise RuntimeError(f"Stored layout {path.name} does not match the circuit at {differs}")
    for fp in board.Footprints():
        old = stored.FindFootprintByReference(fp.GetReference())
        if fp.IsFlipped() != old.IsFlipped():
            fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_TOP_BOTTOM)
        fp.SetOrientation(old.GetOrientation())
        fp.SetPosition(old.GetPosition())
        for pad, old_pad in zip(fp.Pads(), old.Pads()):
            pad.SetLocalZoneConnection(old_pad.GetLocalZoneConnection())
    for old in stored.GetTracks():
        if old.GetClass() == "PCB_VIA":
            new = pcbnew.PCB_VIA(board)
            new.SetPosition(old.GetPosition())
            new.SetDrill(old.GetDrillValue())
            new.SetWidth(old.GetWidth(pcbnew.F_Cu))
        else:
            new = pcbnew.PCB_TRACK(board)
            new.SetStart(old.GetStart())
            new.SetEnd(old.GetEnd())
            new.SetWidth(old.GetWidth())
            new.SetLayer(old.GetLayer())
        board.Add(new)
        new.SetNet(board.FindNet(old.GetNetname()))
    for old in stored.Zones():
        new = pcbnew.ZONE(board)
        new.SetLayer(old.GetFirstLayer())
        outline, source = new.Outline(), old.Outline().Outline(0)
        outline.NewOutline()
        for k in range(source.PointCount()):
            outline.Append(source.CPoint(k).x, source.CPoint(k).y)
        new.SetNet(board.FindNet(old.GetNetname()))
        new.SetLocalClearance(old.GetLocalClearance())
        new.SetMinThickness(old.GetMinThickness())
        new.SetPadConnection(old.GetPadConnection())
        new.SetThermalReliefGap(old.GetThermalReliefGap())
        new.SetThermalReliefSpokeWidth(old.GetThermalReliefSpokeWidth())
        new.SetIslandRemovalMode(old.GetIslandRemovalMode())
        board.Add(new)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    board.BuildConnectivity()
    return True
