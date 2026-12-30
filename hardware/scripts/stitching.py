"""Tie the ground pours of the outer layers and the ground layer together with vias on a grid."""

from __future__ import annotations

from collections.abc import Iterator

import pcbnew

GROUND = "GND"
GRID_MM = 1.5
VIA_MM, DRILL_MM = 0.55, 0.25
EDGE_MM = 0.6
HOLE_TO_HOLE_MM = 0.3
# The pack nets need 0.60 mm to a ground pour (.kicad_dru); a stitching via counts as part of the pour.
PACK_CLEARANCE_MM = 0.6
SIGNAL_CLEARANCE_MM = 0.15
WIDE_CLEARANCE_CLASS_MM = 0.5
OUTER_LAYERS = (pcbnew.F_Cu, pcbnew.B_Cu)


def _clearance(item: pcbnew.BOARD_CONNECTED_ITEM) -> int:
    own = item.GetOwnClearance(pcbnew.F_Cu)
    wide = own >= pcbnew.FromMM(WIDE_CLEARANCE_CLASS_MM)
    return max(own, pcbnew.FromMM(PACK_CLEARANCE_MM if wide else SIGNAL_CLEARANCE_MM))


def _copper(board: pcbnew.BOARD) -> list[pcbnew.BOARD_CONNECTED_ITEM]:
    return [*board.GetTracks(), *(pad for footprint in board.Footprints() for pad in footprint.Pads())]


def _hole_radius(item: pcbnew.BOARD_CONNECTED_ITEM) -> int:
    if isinstance(item, pcbnew.PAD):
        return max(item.GetDrillSizeX(), item.GetDrillSizeY()) // 2
    return item.GetDrillValue() // 2 if item.Type() == pcbnew.PCB_VIA_T else 0


def _blocks(item: pcbnew.BOARD_CONNECTED_ITEM, spot: pcbnew.VECTOR2I, layers: list[int]) -> bool:
    radius = pcbnew.FromMM(VIA_MM) // 2
    if hole := _hole_radius(item):
        reach = hole + pcbnew.FromMM(DRILL_MM) // 2 + pcbnew.FromMM(HOLE_TO_HOLE_MM)
        if (item.GetPosition() - spot).EuclideanNorm() < reach:
            return True
    if item.GetNetname() == GROUND and not isinstance(item, pcbnew.PAD):
        return False
    reach = radius if item.GetNetname() == GROUND else radius + _clearance(item)
    return any(item.IsOnLayer(layer) and item.GetEffectiveShape(layer).Collide(spot, reach) for layer in layers)


def _keepouts(board: pcbnew.BOARD) -> list[pcbnew.ZONE]:
    zones = [*board.Zones(), *(zone for footprint in board.Footprints() for zone in footprint.Zones())]
    return [zone for zone in zones if zone.GetIsRuleArea() and zone.GetDoNotAllowVias()]


def _grid(board: pcbnew.BOARD) -> Iterator[pcbnew.VECTOR2I]:
    box = board.GetBoardEdgesBoundingBox()
    margin, step = pcbnew.FromMM(EDGE_MM + VIA_MM / 2), pcbnew.FromMM(GRID_MM)
    for x in range(box.GetLeft() + margin, box.GetRight() - margin, step):
        for y in range(box.GetTop() + margin, box.GetBottom() - margin, step):
            yield pcbnew.VECTOR2I(x, y)


def _poured(board: pcbnew.BOARD, spot: pcbnew.VECTOR2I) -> bool:
    return all(
        any(
            zone.GetNetname() == GROUND and zone.IsOnLayer(layer) and zone.HitTestFilledArea(layer, spot, 0)
            for zone in board.Zones()
        )
        for layer in OUTER_LAYERS
    )


def stitch(board: pcbnew.BOARD) -> int:
    """Add the vias to a board with filled pours and return their number. The pours must be filled again afterwards."""
    layers = list(board.GetEnabledLayers().CuStack())
    reach = pcbnew.FromMM(VIA_MM / 2 + PACK_CLEARANCE_MM)
    copper = [(item, item.GetBoundingBox().GetInflated(reach)) for item in _copper(board)]
    keepouts = _keepouts(board)
    ground = board.FindNet(GROUND)
    spots = [
        spot
        for spot in _grid(board)
        if _poured(board, spot)
        and not any(zone.Outline().Collide(spot, pcbnew.FromMM(VIA_MM) // 2) for zone in keepouts)
        and not any(box.Contains(spot) and _blocks(item, spot, layers) for item, box in copper)
    ]
    for spot in spots:
        via = pcbnew.PCB_VIA(board)
        via.SetPosition(spot)
        via.SetWidth(pcbnew.FromMM(VIA_MM))
        via.SetDrill(pcbnew.FromMM(DRILL_MM))
        via.SetNet(ground)
        board.Add(via)
    return len(spots)
