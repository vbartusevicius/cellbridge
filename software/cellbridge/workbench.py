"""CellBridge Companion Workbench — Strictly-typed vendor loader, safety policy & report generator."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

import yaml

VENDORS_DIR = Path(__file__).resolve().parent.parent / "vendors"


class Verdict(str, Enum):
    GREEN_HEALTHY = "GREEN"
    YELLOW_ATTENTION = "YELLOW"
    RED_HAZARD = "RED"


@dataclass(frozen=True)
class VendorCapabilities:
    digital_telemetry: bool
    external_balancing: bool
    soft_lockout_reset: bool
    hv_60v_plus: bool
    flexvolt_interlock: bool
    read_only_legal_guard: bool


@dataclass(frozen=True)
class VendorPack:
    vendor_id: str
    display_name: str
    nominal_voltage_v: float
    max_voltage_v: float
    series_cells: int
    adapter_boost_required: bool
    bus: str
    capabilities: VendorCapabilities
    notes: str


@dataclass(frozen=True)
class PackSnapshot:
    vendor_id: str
    serial: str
    cell_voltages_mv: tuple[int, ...]
    temp_c: float
    pack_ir_mohm: float
    cycles: int
    soft_locked: bool = False
    blown_fuse: bool = False
    flexvolt_interlock_ok: bool = True
    external_24v_present: bool = True

    @property
    def pack_voltage_v(self) -> float:
        return round(sum(self.cell_voltages_mv) / 1000.0, 3)

    @property
    def min_cell_mv(self) -> int:
        return min(self.cell_voltages_mv)

    @property
    def max_cell_mv(self) -> int:
        return max(self.cell_voltages_mv)

    @property
    def spread_mv(self) -> int:
        return self.max_cell_mv - self.min_cell_mv


@dataclass(frozen=True)
class DiagnosticReport:
    vendor_id: str
    verdict: Verdict
    headline: str
    reset_allowed: bool
    balance_allowed: bool
    recommended_action: str
    pack_voltage_v: float
    spread_mv: int
    pack_ir_mohm: float


def load_vendor_packs(directory: Path = VENDORS_DIR) -> dict[str, VendorPack]:
    packs: dict[str, VendorPack] = {}
    for p in sorted(directory.glob("*.yaml")):
        raw: dict[str, Any] = yaml.safe_load(p.read_text(encoding="utf-8"))
        caps = raw["capabilities"]
        vp = VendorPack(
            vendor_id=str(raw["vendor_id"]),
            display_name=str(raw["display_name"]),
            nominal_voltage_v=float(raw["nominal_voltage_v"]),
            max_voltage_v=float(raw["max_voltage_v"]),
            series_cells=int(raw["series_cells"]),
            adapter_boost_required=bool(raw["adapter_boost_required"]),
            bus=str(raw["bus"]),
            capabilities=VendorCapabilities(
                digital_telemetry=bool(caps["digital_telemetry"]),
                external_balancing=bool(caps["external_balancing"]),
                soft_lockout_reset=bool(caps["soft_lockout_reset"]),
                hv_60v_plus=bool(caps["hv_60v_plus"]),
                flexvolt_interlock=bool(caps["flexvolt_interlock"]),
                read_only_legal_guard=bool(caps["read_only_legal_guard"]),
            ),
            notes=str(raw["notes"]),
        )
        packs[vp.vendor_id] = vp
    return packs


def evaluate_pack(vendor: VendorPack, snap: PackSnapshot) -> DiagnosticReport:
    """Mirror firmware SafetyHealthGate non-bypassable rules for PC/WebUI Companion Workbench."""
    if snap.blown_fuse:
        return DiagnosticReport(
            vendor.vendor_id, Verdict.RED_HAZARD, "BLOWN PHYSICAL FUSE",
            False, False, "Chemical/pyro fuse blown; pack cannot be reset externally.",
            snap.pack_voltage_v, snap.spread_mv, snap.pack_ir_mohm,
        )
    if snap.min_cell_mv < 2500:
        return DiagnosticReport(
            vendor.vendor_id, Verdict.RED_HAZARD, "CELL <2.5V COPPER-DENDRITE HAZARD",
            False, False, "HARD BLOCK: Do not charge or reset cells below 2.5V (fire hazard).",
            snap.pack_voltage_v, snap.spread_mv, snap.pack_ir_mohm,
        )
    if snap.pack_voltage_v > 75.0 or snap.pack_voltage_v > vendor.max_voltage_v + 1.0:
        return DiagnosticReport(
            vendor.vendor_id, Verdict.RED_HAZARD, "PACK OVERVOLTAGE ENVELOPE",
            False, False, "Exceeds Rev A 0-75V or adapter envelope; HV contactor open.",
            snap.pack_voltage_v, snap.spread_mv, snap.pack_ir_mohm,
        )
    if vendor.capabilities.flexvolt_interlock and not snap.flexvolt_interlock_ok:
        return DiagnosticReport(
            vendor.vendor_id, Verdict.RED_HAZARD, "FLEXVOLT SLIDE-SWITCH INTERLOCK OPEN",
            False, False, "Seat DeWalt 60V FlexVolt cartridge fully to close mechanical interlock.",
            snap.pack_voltage_v, snap.spread_mv, snap.pack_ir_mohm,
        )
    if not (5.0 <= snap.temp_c <= 45.0):
        return DiagnosticReport(
            vendor.vendor_id, Verdict.RED_HAZARD, "TEMPERATURE OUT OF SAFE 5-45C RANGE",
            False, False, "Allow battery pack to stabilize to room temperature before servicing.",
            snap.pack_voltage_v, snap.spread_mv, snap.pack_ir_mohm,
        )

    hv_power_ok = (not vendor.capabilities.hv_60v_plus) or snap.external_24v_present
    reset_ok = (
        vendor.capabilities.soft_lockout_reset
        and not vendor.capabilities.read_only_legal_guard
        and snap.soft_locked
        and snap.spread_mv <= 350
    )
    balance_ok = vendor.capabilities.external_balancing and hv_power_ok and snap.spread_mv >= 30

    if vendor.capabilities.read_only_legal_guard:
        return DiagnosticReport(
            vendor.vendor_id, Verdict.YELLOW_ATTENTION, "READ-ONLY LEGAL DIAGNOSTIC MODE",
            False, False, "Passive telemetry & load IR test only; Fleet/cloud lockouts are never bypassed.",
            snap.pack_voltage_v, snap.spread_mv, snap.pack_ir_mohm,
        )
    if reset_ok:
        return DiagnosticReport(
            vendor.vendor_id, Verdict.YELLOW_ATTENTION, "HEALTHY CELLS — SAFE SOFT-LOCKOUT RESET",
            True, balance_ok, "Snapshot EEPROM to Vault, then execute health-gated lockout reset.",
            snap.pack_voltage_v, snap.spread_mv, snap.pack_ir_mohm,
        )
    if snap.spread_mv > 80:
        action = (
            "Engage external cell-tap balancer."
            if balance_ok
            else "Pack has no external cell taps; connect optional workshop internal balance clip."
        )
        return DiagnosticReport(
            vendor.vendor_id, Verdict.YELLOW_ATTENTION, f"CELL IMBALANCE ({snap.spread_mv} mV SPREAD)",
            False, balance_ok, action,
            snap.pack_voltage_v, snap.spread_mv, snap.pack_ir_mohm,
        )
    return DiagnosticReport(
        vendor.vendor_id, Verdict.GREEN_HEALTHY, "PACK HEALTHY & BALANCED",
        False, False, "No repair action required; print Battery Health Certificate if needed.",
        snap.pack_voltage_v, snap.spread_mv, snap.pack_ir_mohm,
    )
