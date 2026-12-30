"""Read a generated KiCad netlist: parts by reference, and the (reference, pin) nodes of every net."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from kinet2pcb.kinet2pcb import parse_netlist

Node = tuple[str, str]


@dataclass(frozen=True)
class Component:
    value: str
    footprint: str


def read(path: Path) -> tuple[dict[str, Component], dict[str, list[Node]]]:
    parsed = parse_netlist(str(path))
    components = {part.ref: Component(part.value, part.footprint) for part in parsed.parts}
    nets = {net.name: [(pin.ref, pin.num) for pin in net.pins] for net in parsed.nets}
    return components, nets
