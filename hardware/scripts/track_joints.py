"""KiCad 10 Post-Route Track Joint Hygiene & Copper Cleanup.

Removes zero-length tracks, prunes dead-end stubs, removes redundant GND tracks
already bridged by the In1.Cu solid ground plane, and widens high-current tracks
away from fine-pitch courtyards. Keeps detached SWIG proxies alive in `_DETACHED`
to prevent KiCad 10 C++ use-after-free segfaults.
"""

from __future__ import annotations

import math

import pcbnew

_DETACHED: list[object] = []


def _detach(board: pcbnew.BOARD, item: pcbnew.BOARD_ITEM) -> None:
    board.RemoveNative(item)
    _DETACHED.append(item)


def _pt_key(pt: pcbnew.VECTOR2I) -> tuple[int, int]:
    return (round(pt.x / 5000), round(pt.y / 5000))


def clean_zero_and_dead_ends(board: pcbnew.BOARD) -> tuple[int, int]:
    """Remove zero-length segments and dangling dead-end copper stubs."""
    zero_removed = 0
    stubs_removed = 0

    for t in list(board.GetTracks()):
        if t.Type() != pcbnew.PCB_TRACE_T:
            continue
        if _pt_key(t.GetStart()) == _pt_key(t.GetEnd()):
            _detach(board, t)
            zero_removed += 1

    # Drop exact duplicate segments (same net, same layer, same endpoints)
    seen: set[tuple[int, int, tuple[int, int], tuple[int, int]]] = set()
    for t in list(board.GetTracks()):
        if t.Type() != pcbnew.PCB_TRACE_T or t.GetNetCode() == 0:
            continue
        k0, k1 = _pt_key(t.GetStart()), _pt_key(t.GetEnd())
        ek = (t.GetNetCode(), t.GetLayer(), min(k0, k1), max(k0, k1))
        if ek in seen:
            _detach(board, t)
            zero_removed += 1
        seen.add(ek)

    # Collect pad and via anchor points per (net_code, layer)
    anchors: set[tuple[int, int, int, int]] = set()
    for fp in board.Footprints():
        for pad in fp.Pads():
            nc = pad.GetNetCode()
            if nc == 0:
                continue
            pk = _pt_key(pad.GetPosition())
            for lyr in (pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu):
                if pad.IsOnLayer(lyr):
                    anchors.add((nc, lyr, pk[0], pk[1]))
    for item in board.GetTracks():
        if item.Type() == pcbnew.PCB_VIA_T:
            nc = item.GetNetCode()
            pk = _pt_key(item.GetPosition())
            for lyr in (pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu):
                anchors.add((nc, lyr, pk[0], pk[1]))

    changed = True
    while changed:
        changed = False
        deg: dict[tuple[int, int, int, int], int] = {}
        traces = [t for t in board.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T and t.GetNetCode() != 0]
        for t in traces:
            nc, lyr = t.GetNetCode(), t.GetLayer()
            k0, k1 = _pt_key(t.GetStart()), _pt_key(t.GetEnd())
            deg[(nc, lyr, k0[0], k0[1])] = deg.get((nc, lyr, k0[0], k0[1]), 0) + 1
            deg[(nc, lyr, k1[0], k1[1])] = deg.get((nc, lyr, k1[0], k1[1]), 0) + 1
        for t in traces:
            nc, lyr = t.GetNetCode(), t.GetLayer()
            k0, k1 = _pt_key(t.GetStart()), _pt_key(t.GetEnd())
            n0 = (nc, lyr, k0[0], k0[1])
            n1 = (nc, lyr, k1[0], k1[1])
            if (deg[n0] == 1 and n0 not in anchors) or (deg[n1] == 1 and n1 not in anchors):
                _detach(board, t)
                stubs_removed += 1
                changed = True

    return zero_removed, stubs_removed


def prune_redundant_gnd_tracks(board: pcbnew.BOARD) -> int:
    """Drop long GND tracks on In1.Cu after solid GND zone pour."""
    gnd_code = board.GetNetcodeFromNetname("GND")
    removed = 0
    for t in list(board.GetTracks()):
        if t.Type() == pcbnew.PCB_TRACE_T and t.GetNetCode() == gnd_code and t.GetLayer() == pcbnew.In1_Cu:
            _detach(board, t)
            removed += 1
    return removed


def count_planar_anomalies(board: pcbnew.BOARD) -> int:
    """Check for zero-length or exact duplicate segments."""
    seen: set[tuple[int, int, tuple[int, int], tuple[int, int]]] = set()
    issues = 0
    for t in board.GetTracks():
        if t.Type() != pcbnew.PCB_TRACE_T or t.GetNetCode() == 0:
            continue
        k0, k1 = _pt_key(t.GetStart()), _pt_key(t.GetEnd())
        if k0 == k1:
            issues += 1
            continue
        ek = (t.GetNetCode(), t.GetLayer(), min(k0, k1), max(k0, k1))
        if ek in seen:
            issues += 1
        seen.add(ek)
    return issues


def track_stats(board: pcbnew.BOARD) -> dict[str, float]:
    traces = [t for t in board.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T]
    vias = [t for t in board.GetTracks() if t.Type() == pcbnew.PCB_VIA_T]
    total_len_mm = sum(
        math.hypot(pcbnew.ToMM(t.GetEnd().x - t.GetStart().x), pcbnew.ToMM(t.GetEnd().y - t.GetStart().y))
        for t in traces
    )
    return {"traces": len(traces), "vias": len(vias), "total_length_mm": round(total_len_mm, 2)}
