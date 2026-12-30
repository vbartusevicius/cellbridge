"""Work on a stored board: python3 hardware/scripts/layout.py <board> sync | route [seconds] | tidy-silk

hardware/layout/<variant>/<board>/<board>.kicad_pcb is the finished board: placement, copper and silkscreen.

sync       writes the values and part numbers of the generated circuit into it and attaches the project's own 3D
           models. Another pin, net or footprint is an error: such a change needs new copper, not a new text.
route      replaces the copper except the `routing.keep_nets` of layout_<board>.yaml. Only through the plugin's
           route_board.py, which checks the placement first.
tidy-silk  draws the silkscreen again: part labels, pin 1 marks and the plan's `legends`.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Iterable, Mapping
from typing import Any

import pcbnew
import routing
import silkscreen
import yaml
from boardkit import project
from kinet2pcb import kinet2pcb

PartRecord = Mapping[str, Any]
LIBRARY = project.CIRCUITS / "lib"
DEFAULT_ROUTE_SECONDS = 420
# Relative to the project's folder, where `board` and the plugin's 3D check run
OWN_MODELS = "hardware/circuits/lib/cellbridge_3d"
MODEL_BY_FOOTPRINT = {
    "Fuse_1812_4532Metric": "Fuse_1812",
    "Fuse_2512_6332Metric": "Fuse_JFC2410",
    "LED_SK6805-EC20_2.0x2.0mm": "LED_SK6805-EC20",
    "SW_Push_1P1T_XKB_TS-1187A": "Button_TS-1187A",
    "USB_C_Receptacle_HRO_TYPE-C-31-M-12": "USB_C_TYPE-C-31-M-12",
    **{f"JST_XH_B{n}B-XH-A_1x{n:02d}_P2.50mm_Vertical": f"Wires_24AWG_x{n}" for n in (2, 4, 5)},
}
# KiCad's footprint names a file that its model library does not have
STOCK_MODEL_BY_FOOTPRINT = {
    "TI_SO-PowerPAD-8_ThermalVias": "${KICAD10_3DMODEL_DIR}/Package_SO.3dshapes/TI_SO-PowerPAD-8.step",
}
MODEL_BY_VALUE = {"B+_14AWG": "Wire_14AWG_red", "B-_14AWG": "Wire_14AWG_black"}


class LayoutMismatchError(Exception):
    """The stored board was routed for another circuit."""


def footprint_differences(board: pcbnew.BOARD, parts: Iterable[PartRecord]) -> list[str]:
    wanted = {p["ref"]: p["footprint"].split(":")[-1] for p in parts}
    stored = {fp.GetReference(): str(fp.GetFPID().GetLibItemName()) for fp in board.Footprints()}
    return [
        f"{ref}: circuit {wanted.get(ref, 'has no such part')}, board {stored.get(ref, 'has no such part')}"
        for ref in sorted(wanted.keys() | stored.keys())
        if wanted.get(ref) != stored.get(ref)
    ]


def pad_nets(board: pcbnew.BOARD) -> dict[tuple[str, str], str]:
    return {
        (fp.GetReference(), pad.GetNumber()): pad.GetNetname()
        for fp in board.Footprints()
        for pad in fp.Pads()
        if pad.GetNumber() and pad.GetNetname()
    }


def net_differences(circuit: pcbnew.BOARD, stored: pcbnew.BOARD) -> list[str]:
    wanted, found = pad_nets(circuit), pad_nets(stored)
    return [
        f"{ref}.{pin}: circuit {wanted.get((ref, pin), 'open')}, board {found.get((ref, pin), 'open')}"
        for ref, pin in sorted(wanted.keys() | found.keys())
        if wanted.get((ref, pin)) != found.get((ref, pin))
    ]


def circuit_board(name: str) -> pcbnew.BOARD:
    """The generated netlist as an unplaced board."""
    folder = project.BUILD / project.VARIANT / name
    path = folder / f"{name}.unplaced.kicad_pcb"
    kinet2pcb(str(folder / f"{name}.net"), str(path), [str(LIBRARY)])
    return pcbnew.LoadBoard(str(path))


def model_path(value: str, footprint: str) -> str | None:
    """The model that replaces the footprint's own: KiCad has none, or one of a connector where only wires are soldered."""
    if name := MODEL_BY_VALUE.get(value) or MODEL_BY_FOOTPRINT.get(footprint):
        return f"{OWN_MODELS}/{name}.step"
    return STOCK_MODEL_BY_FOOTPRINT.get(footprint)


def replace_model(footprint: pcbnew.FOOTPRINT) -> None:
    path = model_path(footprint.GetValue(), str(footprint.GetFPID().GetLibItemName()))
    if path is None:
        return
    model = pcbnew.FP_3DMODEL()
    model.m_Filename = path
    footprint.Models().clear()
    footprint.Add3DModel(model)


def sync(name: str) -> None:
    path = project.layout_path(name)
    parts = project.parts(name)
    circuit = circuit_board(name)  # before the stored board and kept until its end: otherwise KiCad crashes on some boards
    board = pcbnew.LoadBoard(str(path))
    if problems := footprint_differences(board, parts) + net_differences(circuit, board):
        raise LayoutMismatchError(f"{path.name} does not match its circuit:\n  " + "\n  ".join(problems))
    for part in parts:
        footprint = board.FindFootprintByReference(part["ref"])
        footprint.SetFPIDAsString(part["footprint"])
        footprint.SetValue(part["value"])
        replace_model(footprint)
    board.Save(str(path))


def load_plan(name: str) -> dict[str, Any]:
    path = project.CIRCUITS / "variants" / project.VARIANT / f"layout_{name}.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def route(name: str, seconds: int) -> None:
    path, build = project.layout_path(name), project.BUILD / project.VARIANT / name
    routing.route(path, build, routing.RoutingPlan.from_layout(load_plan(name)), seconds)
    report = routing.drc(path, build / "drc_routed.json")
    if report["violations"] or report["unconnected_items"]:
        raise routing.RoutingFailedError(
            f"{name}: {len(report['unconnected_items'])} unrouted, {len(report['violations'])} DRC errors"
        )


def tidy_silk(name: str) -> None:
    path, plan = project.layout_path(name), load_plan(name)
    board = pcbnew.LoadBoard(str(path))
    legends, wire_names = (
        [(item["text"], item["side"], item["x"], item["y"], item["size"]) for item in plan.get(key, [])]
        for key in ("legends", "wire_names")
    )
    silkscreen.redraw_clean_silkscreen(board, plan["frame"]["size"]["x"], plan["frame"]["size"]["y"], legends=legends, wire_names=wire_names)
    board.Save(str(path))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("board", choices=project.all_boards(project.SPEC, project.VARIANT))
    parser.add_argument("command", choices=["sync", "route", "tidy-silk"])
    parser.add_argument("seconds", nargs="?", type=int, default=DEFAULT_ROUTE_SECONDS)
    args = parser.parse_args()
    try:
        if args.command == "sync":
            sync(args.board)
        elif args.command == "route":
            route(args.board, args.seconds)
        else:
            tidy_silk(args.board)
    except (LayoutMismatchError, routing.RoutingFailedError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
