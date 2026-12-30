"""Check that every supply path of a routed board is wide enough from end to end, not only on most of its length.

The router narrows a track where it has no room, and the design rules accept any width above the factory's minimum.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import pcbnew


@dataclass(frozen=True)
class CurrentPath:
    net: str
    pads: tuple[str, ...]
    min_width: float

    @classmethod
    def from_layout(cls, plan: Mapping[str, Any]) -> tuple[CurrentPath, ...]:
        rows = plan.get("routing", {}).get("current_paths", [])
        return tuple(cls(row["net"], tuple(row["pads"]), float(row["min_width"])) for row in rows)


class _Groups:
    """Copper items that touch each other share a group."""

    def __init__(self, size: int) -> None:
        self._parent = list(range(size))

    def find(self, item: int) -> int:
        while self._parent[item] != item:
            self._parent[item] = self._parent[self._parent[item]]
            item = self._parent[item]
        return item

    def join(self, first: int, second: int) -> None:
        self._parent[self.find(first)] = self.find(second)


def _pad_name(pad: pcbnew.PAD) -> str:
    return f"{pad.GetParentFootprint().GetReference()}.{pad.GetNumber()}"


def _on_net(items: Iterable[Any], net: str) -> list[Any]:
    return [item for item in items if item.GetNetname().rsplit("/", 1)[-1] == net]


def _separate_pads(board: pcbnew.BOARD, path: CurrentPath) -> list[list[str]]:
    """The path's pads, grouped by what copper of at least the minimum width connects."""
    pads = _on_net(board.GetPads(), path.net)
    missing = set(path.pads) - {_pad_name(pad) for pad in pads}
    if missing:
        raise ValueError(f"{path.net}: no such pads on this net: {', '.join(sorted(missing))}")
    copper = _on_net(board.GetTracks(), path.net)
    vias = [item for item in copper if isinstance(item, pcbnew.PCB_VIA)]
    limit = pcbnew.FromMM(path.min_width)
    tracks = [item for item in copper if not isinstance(item, pcbnew.PCB_VIA) and item.GetWidth() >= limit]
    items = [*pads, *vias, *tracks]
    groups = _Groups(len(items))
    first_track = len(pads) + len(vias)
    for index, track in enumerate(tracks, start=first_track):
        for other_index, other in enumerate(items):
            touches = other.IsOnLayer(track.GetLayer()) and any(
                other.HitTest(end) for end in (track.GetStart(), track.GetEnd())
            )
            if other_index != index and touches:
                groups.join(index, other_index)
    for index, via in enumerate(vias, start=len(pads)):
        for pad_index, pad in enumerate(pads):
            if pad.HitTest(via.GetPosition()):
                groups.join(index, pad_index)
    found: dict[int, set[str]] = {}
    for index, pad in enumerate(pads):
        if _pad_name(pad) in path.pads:
            found.setdefault(groups.find(index), set()).add(_pad_name(pad))
    return [sorted(group) for group in found.values()]


def faults(board: pcbnew.BOARD, paths: Sequence[CurrentPath]) -> list[str]:
    messages = []
    for path in paths:
        groups = _separate_pads(board, path)
        if len(groups) > 1:
            parts = " | ".join(" ".join(group) for group in groups)
            messages.append(f"{path.net}: no copper of {path.min_width} mm between {parts}")
    return messages
