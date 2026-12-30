"""Tie the ground pours of the outer layers and the ground layer together with vias on a grid."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

import pcbnew

EDGE_MM = 0.6
HOLE_TO_HOLE_MM = 0.3
# The pack nets need 0.60 mm to a ground pour (.kicad_dru); a stitching via counts as part of the pour.
PACK_CLEARANCE_MM = 0.6
WIDE_CLEARANCE_CLASS_MM = 0.5
OUTER_LAYERS = (pcbnew.F_Cu, pcbnew.B_Cu)


@dataclass(frozen=True)
class Stitching:
    """`routing.stitching` of the layout plan."""

    net: str = "GND"
    grid_mm: float = 1.5
    via_mm: float = 0.55
    drill_mm: float = 0.25
    clearance_mm: float = 0.15      # to signals


def _clearance(item: pcbnew.BOARD_CONNECTED_ITEM, rule: Stitching) -> int:
    own = item.GetOwnClearance(pcbnew.F_Cu)
    wide = own >= pcbnew.FromMM(WIDE_CLEARANCE_CLASS_MM)
    return max(own, pcbnew.FromMM(PACK_CLEARANCE_MM if wide else rule.clearance_mm))


def _copper(board: pcbnew.BOARD) -> list[pcbnew.BOARD_CONNECTED_ITEM]:
    return [*board.GetTracks(), *(pad for footprint in board.Footprints() for pad in footprint.Pads())]


def _hole_radius(item: pcbnew.BOARD_CONNECTED_ITEM) -> int:
    if isinstance(item, pcbnew.PAD):
        return max(item.GetDrillSizeX(), item.GetDrillSizeY()) // 2
    return item.GetDrillValue() // 2 if item.Type() == pcbnew.PCB_VIA_T else 0


def _blocks(item: pcbnew.BOARD_CONNECTED_ITEM, spot: pcbnew.VECTOR2I, layers: list[int], rule: Stitching) -> bool:
    radius = pcbnew.FromMM(rule.via_mm) // 2
    if hole := _hole_radius(item):
        reach = hole + pcbnew.FromMM(rule.drill_mm) // 2 + pcbnew.FromMM(HOLE_TO_HOLE_MM)
        if (item.GetPosition() - spot).EuclideanNorm() < reach:
            return True
    if item.GetNetname() == rule.net and not isinstance(item, pcbnew.PAD):
        return False
    reach = radius if item.GetNetname() == rule.net else radius + _clearance(item, rule)
    return any(item.IsOnLayer(layer) and item.GetEffectiveShape(layer).Collide(spot, reach) for layer in layers)


def _keepouts(board: pcbnew.BOARD) -> list[pcbnew.ZONE]:
    zones = [*board.Zones(), *(zone for footprint in board.Footprints() for zone in footprint.Zones())]
    return [zone for zone in zones if zone.GetIsRuleArea() and zone.GetDoNotAllowVias()]


def _grid(board: pcbnew.BOARD, rule: Stitching) -> Iterator[pcbnew.VECTOR2I]:
    box = board.GetBoardEdgesBoundingBox()
    margin, step = pcbnew.FromMM(EDGE_MM + rule.via_mm / 2), pcbnew.FromMM(rule.grid_mm)
    for x in range(box.GetLeft() + margin, box.GetRight() - margin, step):
        for y in range(box.GetTop() + margin, box.GetBottom() - margin, step):
            yield pcbnew.VECTOR2I(x, y)


def _poured(board: pcbnew.BOARD, spot: pcbnew.VECTOR2I, net: str) -> bool:
    return all(
        any(
            zone.GetNetname() == net and zone.IsOnLayer(layer) and zone.HitTestFilledArea(layer, spot, 0)
            for zone in board.Zones()
        )
        for layer in OUTER_LAYERS
    )


def _reach_ground(board: pcbnew.BOARD, spots: list[pcbnew.VECTOR2I], net: str) -> list[pcbnew.VECTOR2I]:
    """Leave out spots in pieces of the pours that no pad or track of the net reaches, also not through other spots."""
    pieces = [
        (layer, pcbnew.SHAPE_POLY_SET(filled.Outline(index)))
        for zone in board.Zones()
        for layer in OUTER_LAYERS
        if zone.GetNetname() == net and zone.IsOnLayer(layer)
        for filled in [zone.GetFilledPolysList(layer)]
        for index in range(filled.OutlineCount())
    ]
    copper = [item for item in _copper(board) if item.GetNetname() == net]
    grounded = {
        index
        for index, (layer, piece) in enumerate(pieces)
        if any(item.IsOnLayer(layer) and piece.Collide(item.GetEffectiveShape(layer), 0) for item in copper)
    }
    touched = [{index for index, (_, piece) in enumerate(pieces) if piece.Contains(spot)} for spot in spots]
    while fresh := {index for group in touched if group & grounded for index in group} - grounded:
        grounded |= fresh
    return [spot for spot, group in zip(spots, touched, strict=True) if group & grounded]


def stitch(board: pcbnew.BOARD, rule: Stitching) -> int:
    """Add the vias to a board with filled pours and return their number. The pours must be filled again afterwards."""
    layers = list(board.GetEnabledLayers().CuStack())
    reach = pcbnew.FromMM(rule.via_mm / 2 + PACK_CLEARANCE_MM)
    copper = [(item, item.GetBoundingBox().GetInflated(reach)) for item in _copper(board)]
    keepouts = _keepouts(board)
    ground = board.FindNet(rule.net)
    spots = [
        spot
        for spot in _grid(board, rule)
        if _poured(board, spot, rule.net)
        and not any(zone.Outline().Collide(spot, pcbnew.FromMM(rule.via_mm) // 2) for zone in keepouts)
        and not any(box.Contains(spot) and _blocks(item, spot, layers, rule) for item, box in copper)
    ]
    spots = _reach_ground(board, spots, rule.net)
    for spot in spots:
        via = pcbnew.PCB_VIA(board)
        via.SetPosition(spot)
        via.SetWidth(pcbnew.FromMM(rule.via_mm))
        via.SetDrill(pcbnew.FromMM(rule.drill_mm))
        via.SetNet(ground)
        board.Add(via)
    return len(spots)
