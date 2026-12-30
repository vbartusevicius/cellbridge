"""Route the free nets of a stored board with fastroute; the placement and the plan's `keep_nets` copper stay."""

from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import current_paths
import pcbnew
import stitching
import track_joints

SUPPLY_CLASS = "SUPPLY"
SUPPLY_CLEARANCE, SUPPLY_VIA, SUPPLY_DRILL = 0.135, 0.5, 0.25
EDGE_UM = 550
# KiCad deletes the C++ object with its last Python reference, which crashes while the board still uses it.
_DETACHED: list[object] = []


class RoutingFailedError(Exception):
    """The router left connections open or broke a design rule."""


@dataclass(frozen=True)
class RoutingPlan:
    supply_nets: frozenset[str]
    supply_width: float
    keep_nets: frozenset[str]
    first_classes: tuple[str, ...]
    current_paths: tuple[current_paths.CurrentPath, ...]
    stitching: stitching.Stitching = field(default_factory=stitching.Stitching)

    @classmethod
    def from_layout(cls, plan: Mapping[str, Any]) -> RoutingPlan:
        frame, routing = plan["frame"], plan.get("routing", {})
        return cls(
            frozenset(frame["power_nets"]),
            float(routing.get("supply_width", frame["power_track_width"])),
            frozenset(routing.get("keep_nets", [])),
            tuple(routing.get("first_classes", [])),
            current_paths.CurrentPath.from_layout(plan),
            stitching.Stitching(**routing.get("stitching", {})),
        )


def drc(path: Path, report: Path) -> dict[str, Any]:
    subprocess.run(
        ["kicad-cli", "pcb", "drc", "--format", "json", "--severity-error", "--output", str(report), str(path)],
        capture_output=True,
        check=True,
    )
    return json.loads(report.read_text(encoding="utf-8"))


def _remove(board: pcbnew.BOARD, item: pcbnew.BOARD_ITEM) -> None:
    _DETACHED.append(item)
    board.RemoveNative(item)


def _prepare(board: pcbnew.BOARD, plan: RoutingPlan) -> None:
    for track in list(board.GetTracks()):
        if track.GetNetname() in plan.keep_nets:
            track.SetLocked(True)
        else:
            _remove(board, track)
    settings = board.GetDesignSettings().m_NetSettings
    signal = settings.GetDefaultNetclass()  # carries the via of this board's layer count
    supply = pcbnew.NETCLASS(SUPPLY_CLASS)
    supply.SetTrackWidth(pcbnew.FromMM(plan.supply_width))
    supply.SetClearance(pcbnew.FromMM(SUPPLY_CLEARANCE))
    supply.SetViaDiameter(max(pcbnew.FromMM(SUPPLY_VIA), signal.GetViaDiameter()))
    supply.SetViaDrill(max(pcbnew.FromMM(SUPPLY_DRILL), signal.GetViaDrill()))
    settings.SetNetclass(SUPPLY_CLASS, supply)
    for net in sorted(plan.supply_nets - plan.keep_nets):
        settings.SetNetclassPatternAssignment(net, SUPPLY_CLASS)
    board.SynchronizeNetsAndNetClasses(True)


def _neck_um(board: pcbnew.BOARD) -> int:
    return board.GetDesignSettings().m_TrackMinWidth // 1000


def _fastroute(board: pcbnew.BOARD, session: Path, seconds: int, options: Sequence[str]) -> None:
    """Route the open connections of `board`; its locked tracks stay."""
    dsn = session.with_suffix(".dsn")
    session.unlink(missing_ok=True)
    pcbnew.ExportSpecctraDSN(board, str(dsn))
    run = subprocess.run(
        [
            "fastroute", "-de", str(dsn), "-do", str(session), f"--max-time={seconds}",
            "--router.fanout.enabled=false", f"--router.min_trace_width_um={_neck_um(board)}",
            f"--router.copper_to_edge_clearance_um={EDGE_UM}", f"--report={session.with_suffix('.route.json')}", *options,
        ],
        capture_output=True,
        text=True,
        check=False,
    )  # fmt: skip
    if run.returncode or not session.is_file():
        raise RoutingFailedError(f"fastroute failed ({run.returncode}):\n{(run.stdout + run.stderr)[-2000:]}")
    if not pcbnew.ImportSpecctraSES(board, str(session)):
        raise RoutingFailedError("KiCad could not import the routed session")


def _route_first(board: pcbnew.BOARD, session: Path, plan: RoutingPlan, seconds: int) -> None:
    """Give the wide supply tracks the empty board: later the router would squeeze them between the signals."""
    classes = {str(net.GetNetClassName()) for net in board.GetNetsByName().values() if net.GetNetCode()}
    unknown = set(plan.first_classes) - classes
    if unknown:
        raise ValueError(f"routing.first_classes: no net uses {', '.join(sorted(unknown))}")
    others = sorted("default" if name == "Default" else name for name in classes - set(plan.first_classes))
    _fastroute(board, session, seconds, [f"--router.autorouter.ignore_net_classes={','.join(others)}"])
    for track in board.GetTracks():
        track.SetLocked(True)


def route(path: Path, build: Path, plan: RoutingPlan, seconds: int) -> None:
    board = pcbnew.LoadBoard(str(path))
    _prepare(board, plan)
    unrouted, session = build / f"{path.stem}.unrouted.kicad_pcb", build / f"{path.stem}.ses"
    board.Save(str(unrouted))
    for suffix in (".kicad_pro", ".kicad_dru"):  # the pours follow these clearances when they are filled again
        shutil.copyfile(path.with_suffix(suffix), unrouted.with_suffix(suffix))
    # The pours would block the signals that cross the ground layer, so the router does not see them.
    for zone in list(board.Zones()):
        if not zone.GetIsRuleArea():
            _remove(board, zone)
    if plan.first_classes:
        _route_first(board, session, plan, seconds)
    _fastroute(board, session, seconds, [f"--router.neck_width_um={_neck_um(board)}"])
    routed = pcbnew.LoadBoard(str(unrouted))
    for track in board.GetTracks():
        if track.GetNetname() not in plan.keep_nets:
            copy = track.Duplicate()
            routed.Add(copy)
            copy.SetNet(routed.FindNet(track.GetNetname()))
    for track in routed.GetTracks():
        track.SetLocked(False)
    track_joints.clean_zero_and_dead_ends(routed)
    removal = [(zone, zone.GetIslandRemovalMode()) for zone in routed.Zones()]
    for zone, _ in removal:
        zone.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_NEVER)  # an island gets its connection from the vias below
    pcbnew.ZONE_FILLER(routed).Fill(routed.Zones())
    print(f"{path.stem}: {stitching.stitch(routed, plan.stitching)} ground stitching vias")
    for zone, mode in removal:
        zone.SetIslandRemovalMode(mode)
    pcbnew.ZONE_FILLER(routed).Fill(routed.Zones())
    routed.Save(str(path))
    if thin := current_paths.faults(routed, plan.current_paths):
        raise RoutingFailedError("Supply paths too thin:\n" + "\n".join(thin))
