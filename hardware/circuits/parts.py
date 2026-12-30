"""Part helpers for the circuit files. Nets are given by name or as Net objects; a name always means the same net."""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager

from boardkit.common import passive_source
from skidl import SKIDL, TEMPLATE, Net, Part, Pin

NetLike = Net | str
Pins = Sequence[tuple[str, str]]

RESISTOR_FOOTPRINTS = {
    "0805": "Resistor_SMD:R_0805_2012Metric",
    "1206": "Resistor_SMD:R_1206_3216Metric",
    "2512": "Resistor_SMD:R_2512_6332Metric",
}
CAPACITOR_FOOTPRINTS = {
    "0805": "Capacitor_SMD:C_0805_2012Metric",
    "1206": "Capacitor_SMD:C_1206_3216Metric",
}


_open_blocks = ["misc"]


@contextmanager
def block(name: str) -> Iterator[None]:
    """Parts made inside belong together: the placer keeps a block's parts beside each other."""
    _open_blocks.append(name)
    try:
        yield
    finally:
        _open_blocks.pop()


def net(name: str) -> Net:
    return Net.fetch(name)


def _as_net(value: NetLike) -> Net:
    return net(value) if isinstance(value, str) else value


def make_part(
    name: str,
    ref: str,
    value: str,
    footprint: str,
    pins: Pins,
    *,
    mpn: str,
    lcsc: str = "",
    mfr: str = "",
    assembly: str = "jlc",
    source: str = "",
    footprint_ref: str = "",
) -> Part:
    """`assembly`: "jlc" (placed by JLCPCB), "hand", or "none" (copper only). `footprint_ref`: the JLCPCB number whose
    footprint verifies a part that is bought elsewhere."""
    template = Part(name=name, dest=TEMPLATE, tool=SKIDL, ref_prefix=ref.rstrip("0123456789"), footprint=footprint)
    for number, pin_name in pins:
        template += Pin(num=number, name=pin_name, func=Pin.types.PASSIVE)
    part = template(value=value, tag=ref)
    part.ref = ref
    part.fields.update(
        {
            "Manufacturer": mfr,
            "Manufacturer_Part_Number": mpn,
            "LCSC": lcsc,
            "Assembly": assembly,
            "Source": source,
            "Footprint_Reference": footprint_ref,
            "Place": _open_blocks[-1],
        }
    )
    return part


def connect(part: Part, nets: Mapping[str, NetLike]) -> Part:
    for pin, target in nets.items():
        part[pin] += _as_net(target)
    return part


def _passive(symbol: str, ref: str, value: str, footprint: str, a: NetLike, b: NetLike) -> Part:
    sourcing = passive_source(symbol, value, footprint)
    part = make_part(
        symbol,
        ref,
        value,
        footprint,
        [("1", "1"), ("2", "2")],
        mpn=sourcing["Manufacturer_Part_Number"],
        lcsc=sourcing["LCSC"],
        mfr=sourcing["Manufacturer"],
    )
    return connect(part, {"1": a, "2": b})


def res(ref: str, value: str, a: NetLike, b: NetLike, *, pkg: str = "0805") -> Part:
    return _passive("R", ref, value, RESISTOR_FOOTPRINTS[pkg], a, b)


def cap(ref: str, value: str, a: NetLike, b: NetLike, *, pkg: str = "0805") -> Part:
    return _passive("C", ref, value, CAPACITOR_FOOTPRINTS[pkg], a, b)


def diode(
    ref: str,
    value: str,
    *,
    anode: NetLike,
    cathode: NetLike,
    lcsc: str,
    mfr: str,
    mpn: str = "",
    footprint: str = "Diode_SMD:D_SOD-123",
) -> Part:
    """KiCad's diode footprints have the cathode on pad 1."""
    part = make_part(value, ref, value, footprint, [("1", "K"), ("2", "A")], mpn=mpn or value, lcsc=lcsc, mfr=mfr)
    return connect(part, {"1": cathode, "2": anode})


def fet(
    ref: str, value: str, *, gate: NetLike, source: NetLike, drain: NetLike, lcsc: str, mfr: str, mpn: str = ""
) -> Part:
    part = make_part(
        value,
        ref,
        value,
        "Package_TO_SOT_SMD:SOT-23",
        [("1", "G"), ("2", "S"), ("3", "D")],
        mpn=mpn or value,
        lcsc=lcsc,
        mfr=mfr,
    )
    return connect(part, {"1": gate, "2": source, "3": drain})


def fet_2n7002(ref: str, *, gate: NetLike, source: NetLike, drain: NetLike) -> Part:
    return fet(ref, "2N7002", gate=gate, source=source, drain=drain, lcsc="C8545", mfr="CJ")


def pfet_ao3401a(ref: str, *, gate: NetLike, source: NetLike, drain: NetLike) -> Part:
    return fet(ref, "AO3401A", gate=gate, source=source, drain=drain, lcsc="C15127", mfr="AOS")


def pfet_si2309(ref: str, *, gate: NetLike, source: NetLike, drain: NetLike) -> Part:
    return fet(ref, "Si2309CDS", gate=gate, source=source, drain=drain, lcsc="C10493", mfr="Vishay")


def pfet_ao4421(ref: str, *, gate: NetLike, source: NetLike, drain: NetLike) -> Part:
    part = make_part(
        "AO4421_SO8",
        ref,
        "AO4421",
        "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
        [("1", "S"), ("2", "S"), ("3", "S"), ("4", "G"), ("5", "D"), ("6", "D"), ("7", "D"), ("8", "D")],
        mpn="AO4421",
        lcsc="C33484",
        mfr="Alpha & Omega",
    )
    return connect(part, {**dict.fromkeys("123", source), "4": gate, **dict.fromkeys("5678", drain)})


def ldo_rs3007_5v(ref: str, *, vin: NetLike, vout: NetLike, gnd: NetLike) -> Part:
    """45 V input, 55 V absolute maximum. Needs 1 to 10 uF at the output."""
    part = make_part(
        "RS3007-5.0",
        ref,
        "RS3007-5.0",
        "Package_TO_SOT_SMD:SOT-23",
        [("1", "GND"), ("2", "VOUT"), ("3", "VIN")],
        mpn="RS3007-5.0AYF3",
        lcsc="C5372518",
        mfr="Jiangsu RUNIC Tech",
    )
    return connect(part, {"1": gnd, "2": vout, "3": vin})


def npn_mmbt5551(ref: str, *, base: NetLike, emitter: NetLike, collector: NetLike) -> Part:
    part = make_part(
        "MMBT5551",
        ref,
        "MMBT5551",
        "Package_TO_SOT_SMD:SOT-23",
        [("1", "B"), ("2", "E"), ("3", "C")],
        mpn="MMBT5551",
        lcsc="C2145",
        mfr="CJ",
    )
    return connect(part, {"1": base, "2": emitter, "3": collector})


def pnp_mmbt5401(ref: str, *, base: NetLike, emitter: NetLike, collector: NetLike) -> Part:
    part = make_part(
        "MMBT5401",
        ref,
        "MMBT5401",
        "Package_TO_SOT_SMD:SOT-23",
        [("1", "B"), ("2", "E"), ("3", "C")],
        mpn="MMBT5401(RANGE:200-300)",
        lcsc="C8326",
        mfr="CJ",
    )
    return connect(part, {"1": base, "2": emitter, "3": collector})


def zener_12v(ref: str, *, anode: NetLike, cathode: NetLike) -> Part:
    return diode(ref, "BZT52C12", anode=anode, cathode=cathode, lcsc="C19077410", mfr="")


def zener_4v3(ref: str, *, anode: NetLike, cathode: NetLike) -> Part:
    return diode(ref, "BZT52C4V3", anode=anode, cathode=cathode, lcsc="C2115", mfr="")


def clamp_bat54s(ref: str, low: str, high: str, middle: str) -> None:
    """Clamps `middle` between `low` and `high`."""
    pins = [("1", "A1"), ("2", "K2"), ("3", "K1/A2")]
    part = make_part("BAT54S", ref, "BAT54S", "Package_TO_SOT_SMD:SOT-23", pins, mpn="BAT54S", lcsc="C7420333")
    connect(part, {"1": low, "2": high, "3": middle})


def diode_1n4148w(ref: str, *, anode: NetLike, cathode: NetLike) -> Part:
    return diode(ref, "1N4148W", anode=anode, cathode=cathode, lcsc="C81598", mfr="")


def diode_bat46w(ref: str, *, anode: NetLike, cathode: NetLike) -> Part:
    return diode(ref, "BAT46W", anode=anode, cathode=cathode, lcsc="C83152", mfr="Diodes Incorporated")


def diode_us1m(ref: str, *, anode: NetLike, cathode: NetLike) -> Part:
    return diode(ref, "US1M", anode=anode, cathode=cathode, lcsc="C412437", mfr="", footprint="Diode_SMD:D_SMA")


def wires(ref: str, value: str, count: int, nets: Sequence[NetLike], *, mpn: str, source: str) -> Part:
    """Wires soldered into a JST-XH hole pattern; no connector is fitted."""
    footprint = f"Connector_JST:JST_XH_B{count}B-XH-A_1x{count:02d}_P2.50mm_Vertical"
    pins = [(str(i), f"Pin_{i}") for i in range(1, count + 1)]
    part = make_part("WIRES", ref, value, footprint, pins, mpn=mpn, assembly="hand", source=source)
    return connect(part, {str(i): target for i, target in enumerate(nets, 1)})
