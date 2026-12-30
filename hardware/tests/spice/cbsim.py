"""ngspice decks emitted from the RELEASED boards (pad nets + values read with pcbnew), base stitched to an adapter
through dock J1.  No topology is typed in: a part whose value has no model raises.  Models are datasheet-fitted
approximations, not vendor models; numbers marked (est.) are engineering estimates."""
from __future__ import annotations

import math
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import pairwise
from pathlib import Path

import numpy as np
import pcbnew
import yaml

ROOT = Path(__file__).resolve().parents[3]
REL = ROOT / "hardware/releases/evt-reva"
STACKUP = yaml.safe_load((ROOT / "hardware/product/spec.yaml").read_text(encoding="utf-8"))["mechanical"]["pcb_mm"]
BRANDS = ("makita_lxt", "milwaukee_m18", "hikoki_multivolt", "dewalt_20v_60v", "dyson_v6_v15")

# Capacitance left at the working DC bias (est., 1206/0805 X5R/X7R/X7S class II MLCC)
BIAS = {"10uF 50V": 0.40, "4.7uF 100V": 0.45, "22uF": 0.75, "10uF": 0.65}

MODELS = """
.model M_AO4421 VDMOS(pchan Vto=-2.1 Kp=28 Rd=18m Rs=8m Rg=3 Cgs=2.8n Cgdmax=900p Cgdmin=120p Cjo=600p Is=1e-10 Rb=20m)
.model M_AO4266E VDMOS(nchan Vto=1.9 Kp=60 Rd=6m Rs=3m Rg=1.5 Cgs=900p Cgdmax=400p Cgdmin=12p Cjo=500p Is=1e-10 Rb=15m)
.model M_AOD2544 VDMOS(nchan Vto=2.1 Kp=30 Rd=40m Rs=8m Rg=2 Cgs=670p Cgdmax=250p Cgdmin=4p Cjo=600p Is=1e-10 Rb=10m)
.model M_SI2325 VDMOS(pchan Vto=-3.3 Kp=1.5 Rd=0.9 Rs=0.05 Rg=9 Cgs=490p Cgdmax=150p Cgdmin=16p Cjo=150p Is=1e-11 Rb=0.1)
.model M_AO3401A VDMOS(pchan Vto=-0.9 Kp=14 Rd=25m Rs=10m Rg=5 Cgs=600p Cgdmax=250p Cgdmin=50p Cjo=150p Is=1e-10 Rb=30m)
.model M_2N7002 VDMOS(nchan Vto={VTN} Kp=0.18 Rd=1.6 Rs=0.3 Rg=10 Cgs=40p Cgdmax=25p Cgdmin=3p Cjo=40p Is=1e-12 Rb=0.3)
.model Q5551 NPN(Is=2e-14 Bf=120 Vaf=200 Ikf=0.12 Rb=20 Rc=1 Re=0.2 Cje=20p Cjc=6p Tf=0.5n)
.model D_SS56 D(Is=2e-6 N=1.05 Rs=28m Cjo=300p BV=66 IBV=1m)
.model D_SS310 D(Is=5e-7 N=1.08 Rs=45m Cjo=200p BV=110 IBV=1m)
.model D_US1M D(Is=3e-9 N=1.9 Rs=60m Cjo=15p BV=1050 IBV=1m)
.model D_B5819 D(Is=3e-6 N=1.05 Rs=120m Cjo=110p BV=44 IBV=1m)
.model D_4148 D(Is=4e-9 N=1.9 Rs=0.6 Cjo=2p BV=110 IBV=10u)
.model D_BAT54 D(Is=2e-7 N=1.05 Rs=2 Cjo=10p BV=33 IBV=10u)
.model D_Z12 D(Is=1e-11 N=1.6 Rs=8 Cjo=80p BV=11.85 IBV=5m)
.model D_Z5V1 D(Is=1e-11 N=1.6 Rs=20 Cjo=150p BV=4.95 IBV=5m)
.model D_FWD D(Is=1e-9 N=1.4 Rs=20m Cjo=500p BV=1000 IBV=1u)
.model D_TVS26 D(Is=1e-12 N=1 Rs=0.33 Cjo=1.5n BV=30.4 IBV=1m)
.model D_TVS70 D(Is=1e-12 N=1 Rs=2.3 Cjo=500p BV=81.9 IBV=1m)
.model D_TVS5 D(Is=1e-9 N=1.4 Rs=35m Cjo=3n BV=6.7 IBV=10m)
.model D_TVS24 D(Is=1e-9 N=1.4 Rs=2 Cjo=200p BV=28 IBV=1m)
.model D_TVS30 D(Is=1e-9 N=1.4 Rs=1.1 Cjo=400p BV=35 IBV=1m)
"""


@dataclass
class Board:
    name: str
    parts: dict[str, dict]           # ref -> {"v": value, "p": {pad: net}}
    path_r: dict[tuple, float] = field(default_factory=dict)


def released(slug: str | None) -> Path:
    name = "cellbridge_base" if slug is None else f"adapter_{slug}"
    return REL / name / f"{name}.kicad_pcb"


def load(slug: str | None) -> Board:
    b = pcbnew.LoadBoard(str(released(slug)))
    b.BuildConnectivity()
    assert b.GetConnectivity().GetUnconnectedCount(False) == 0, f"{slug}: open copper"
    return Board(slug or "base", {
        f.GetReference(): {"v": f.GetValue(), "p": {p.GetNumber(): p.GetNetname() for p in f.Pads() if p.GetNumber()}}
        for f in b.GetFootprints()})


def sheet_ohm(layer: int) -> float:
    ounces = STACKUP["copper_outer_oz" if layer in (pcbnew.F_Cu, pcbnew.B_Cu) else "copper_inner_oz"]
    return 5.0e-4 / ounces


def copper_r(slug: str | None, net: str, src: tuple[str, set[str]], dst: tuple[str, set[str]],
             probe: tuple[str, str] | None = None) -> float:
    """DC resistance between two pads (or pad groups) over the routed tracks, vias and filled zones of one net.
    A filled zone counts as 0 ohm, so this cannot judge a path through the ground plane.
    dst refs may be a comma list ("R35,R36").  With probe: resistance seen between src and that no-current pad."""
    b = pcbnew.LoadBoard(str(released(slug)))
    mm = pcbnew.ToMM
    code = b.GetNetcodeFromNetname(net)
    parent: dict = {}

    def find(a):
        parent.setdefault(a, a)
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    items = [t for t in b.GetTracks() if t.GetNetCode() == code]
    segs = [t for t in items if t.Type() != pcbnew.PCB_VIA_T]
    pts: dict[int, set] = {}
    for t in items:
        for la in ([t.GetLayer()] if t.Type() != pcbnew.PCB_VIA_T else [la for la in b.GetEnabledLayers().CuStack()]):
            pts.setdefault(la, set()).update({(t.GetStart().x, t.GetStart().y), (t.GetEnd().x, t.GetEnd().y)})
    for t in items:
        if t.Type() == pcbnew.PCB_VIA_T:
            las = list(b.GetEnabledLayers().CuStack())
            for la in las[1:]:
                parent[find((la, t.GetStart().x, t.GetStart().y))] = find((las[0], t.GetStart().x, t.GetStart().y))
    pads = [p for f in b.GetFootprints() for p in f.Pads() if p.GetNetCode() == code]
    for p in pads:
        key = ("pad", p.GetParentFootprint().GetReference(), p.GetNumber())
        for la, ps in pts.items():
            if p.IsOnLayer(la):
                for q in ps:
                    if p.GetEffectiveShape(la).Collide(pcbnew.VECTOR2I(*q), 1000):
                        parent[find((la, *q))] = find(key)
    for z in b.Zones():
        if z.GetNetCode() != code or z.GetIsRuleArea():
            continue
        for la in z.GetLayerSet().CuStack():
            fill = z.GetFilledPolysList(la)
            for i in range(fill.OutlineCount()):
                poly = pcbnew.SHAPE_POLY_SET(fill.Outline(i))
                key = ("zone", z.m_Uuid.AsString(), la, i)
                for q in pts.get(la, ()):
                    if poly.Collide(pcbnew.VECTOR2I(*q), 1000):
                        parent[find((la, *q))] = find(key)
                for p in pads:
                    if p.IsOnLayer(la) and poly.Collide(p.GetPosition(), int(p.GetBoundingRadius())):
                        parent[find(("pad", p.GetParentFootprint().GetReference(), p.GetNumber()))] = find(key)
    edges = []
    for t in segs:
        a, e, la = t.GetStart(), t.GetEnd(), t.GetLayer()
        ln = math.hypot(e.x - a.x, e.y - a.y)
        if ln == 0:
            continue
        on = []
        for q in pts[la]:
            u = ((q[0] - a.x) * (e.x - a.x) + (q[1] - a.y) * (e.y - a.y)) / ln**2
            d = math.hypot(q[0] - a.x - u * (e.x - a.x), q[1] - a.y - u * (e.y - a.y))
            if -1e-9 <= u <= 1 + 1e-9 and d < t.GetWidth() / 2:
                on.append((u, q))
        on.sort()
        for (u0, q0), (u1, q1) in pairwise(on):
            edges.append(((la, *q0), (la, *q1), max(sheet_ohm(la) * (u1 - u0) * mm(int(ln)) / mm(t.GetWidth()), 1e-7)))
    s, d = ({("pad", ref, n) for ref in g[0].split(",") for n in g[1]} for g in (src, dst))
    for grp in (s, d):
        first = next(iter(grp))
        for k in grp:
            parent[find(k)] = find(first)
    idx: dict = {}
    for a, e, _ in edges:
        for k in (find(a), find(e)):
            idx.setdefault(k, len(idx))
    a, e = find(next(iter(s))), find(next(iter(d)))
    if a == e:
        return 0.0
    assert a in idx and e in idx, f"{net}: pad not on track graph"
    g = np.zeros((len(idx), len(idx)))
    for p, q, r in edges:
        i, j = idx[find(p)], idx[find(q)]
        if i != j:
            g[i, i] += 1 / r
            g[j, j] += 1 / r
            g[i, j] -= 1 / r
            g[j, i] -= 1 / r
    g += np.eye(len(idx)) * 1e-9
    rhs = np.zeros(len(idx))
    rhs[idx[a]], rhs[idx[e]] = 1, -1
    v = np.linalg.solve(g, rhs)
    return float(v[idx[a]] - v[idx[find(("pad", *probe))] if probe else idx[e]])


PACK_FUSE_OHM = 0.0356  # JDT JFC2410-1200TS datasheet, typical cold resistance
BANK = "R35,R36,R37,R38,R68,R69,R70,R71"


@lru_cache
def pulse_path(slug: str) -> dict[str, float]:
    """Copper between the pack lugs and the sense points (ohm), carried by the pulse current."""
    dock_p, dock_n = ("J1", {"1", "2", "3"}), ("J1", {"6", "7", "8"})
    return {
        "a_pos": copper_r(slug, "PACK_POS", ("P1", {"1"}), dock_p), "a_neg": copper_r(slug, "PACK_NEG", ("P2", {"1"}), dock_n),
        "pos_raw": copper_r(None, "PACK_POS_RAW", dock_p, ("F1", {"1"})), "neg": copper_r(None, "PACK_NEG", dock_n, ("R39", {"1"})),
        "sense": copper_r(None, "PACK_POS", ("F1", {"2"}), (BANK, {"1"}), probe=("Q3", "2")),
    }


def fixture_mohm(slug: str, wire: float = 0.012, dock: float = 0.02) -> float:
    """What the firmware subtracts: wires, dock contacts, fuse, copper and the 10 mOhm shunt (INA228 reads against GND)."""
    return 1e3 * (sum(pulse_path(slug).values()) + wire + 2 * dock / 3 + PACK_FUSE_OHM + 0.010)


def num(v: str) -> float:
    m = re.match(r"([\d.]+)\s*(mR|m|R|k|M|uF|nF|pF|uH|nH)?", v)
    assert m, v
    return float(m[1]) * {"mR": 1e-3, "m": 1e-3, "R": 1, "k": 1e3, "M": 1e6, "uF": 1e-6, "nF": 1e-9, "pF": 1e-12, "uH": 1e-6, "nH": 1e-9, None: 1}[m[2]]


NMOS3 = {"2N7002": "M_2N7002", "AOD2544": "M_AOD2544"}
D2 = {"SS56": "D_SS56", "SS310": "D_SS310", "US1M": "D_US1M", "US1M_1000V": "D_US1M", "B5819W": "D_B5819", "1N4148W": "D_4148",
      "BZT52C12": "D_Z12", "BZT52C5V1": "D_Z5V1", "SMBJ5.0A": "D_TVS5", "SMF24A": "D_TVS24", "SMBJ30A": "D_TVS30"}
PASSIVE_SKIP = re.compile(r"^(MH|TP|LED|SW|J[2-9]|P[12]$|U1$|U2$|U4$|BZ|U6$|U8$|K1$)")


class Deck:
    """Base alone, or base + adapter, as one ngspice netlist.  Node = net name; adapter nets get prefix a_."""

    def __init__(self, brand: str | None, *, vtn: float = 1.8, bias: dict | None = None, z_n: float = 8.0,
                 boost: bool = False, drop: set[str] = frozenset(), only_adapter: bool = False, dcr_dock: float = 0.02, copper: bool = True):
        self.brand, self.lines, self.zn, self.boost, self.drop = brand, [], z_n, boost, set(drop)
        self.bias = BIAS if bias is None else bias
        self.vtn = vtn
        self.copper = copper and not only_adapter
        self.modelled: set[str] = set()
        self.external: set[str] = set()
        self.boards = {}
        if not only_adapter:
            self.boards[""] = load(None)
        if brand:
            self.boards["a_"] = load(brand)
        for pre, b in self.boards.items():
            for ref, q in b.parts.items():
                self._emit(pre, ref, q)
        if brand and not only_adapter:
            bj, aj = self.boards[""].parts["J1"]["p"], self.boards["a_"].parts["J1"]["p"]
            for pin in bj:
                if bj[pin] and aj[pin]:
                    self.add(f"Rdock{pin} {self.n('', bj[pin])} {self.n('a_', aj[pin])} {dcr_dock}")
                else:
                    assert not bj[pin] and not aj[pin], f"dock pin {pin} one-sided"

    def add(self, *ls: str) -> Deck:
        self.lines += ls
        return self

    @staticmethod
    def n(pre: str, net: str) -> str:
        if net == "GND":
            return "0"
        return (pre + net).lower().replace("/", "_").replace("$", "_")

    def _emit(self, pre: str, ref: str, q: dict) -> None:
        v, t = q["v"], pre + ref
        p = {k: (self.n(pre, x) if x else f"nc_{t}_{k}".lower()) for k, x in q["p"].items()}
        if t in self.drop:
            return
        if ref.startswith("MH") or ref == "J1" or PASSIVE_SKIP.match(ref):
            self.external.add(t)
            if ref in ("U6", "U8"):            # SRV05-4: 3 pF per line, clamp to VCC/GND
                for k in ("1", "3"):
                    self.add(f"C{t}{k} {p[k]} 0 3p", f"D{t}{k}a 0 {p[k]} D_4148", f"D{t}{k}b {p[k]} {p['5']} D_4148")
            return
        self.modelled.add(t)
        if re.match(r"R\d", ref):
            self.add(f"R{t} {p['1']} {p['2']} {num(v)}")
        elif re.match(r"C\d", ref):
            c = num(v) * self.bias.get(v, 1.0)
            self.add(f"C{t} {p['1']} {t}_x {c:.4g}", f"R{t}e {t}_x {p['2']} 5m")
        elif ref == "FB1":
            self.add(f"R{t} {p['1']} {t}_x 80m", f"L{t} {t}_x {p['2']} 0.6u", f"R{t}p {t}_x {p['2']} 600")
        elif re.match(r"F\d", ref):
            self.add(f"R{t} {p['1']} {p['2']} {({'2A_': PACK_FUSE_OHM, '3A_': 0.02, '1.5': 0.06})[v[:3]]}")
        elif re.match(r"L\d", ref):
            if v.startswith("47uH"):           # YNR1050-470M: 163 mOhm, -30 % at 3.3 A
                self.add(f"B{t} {t}_i {p['2']} I = v({t}_f)/47u*(1+0.1*(v({t}_f)/47u/3.3)**4)", f"G{t} 0 {t}_f {t}_i {p['2']} 1",
                         f"C{t} {t}_f 0 1 IC=0", f"R{t}f {t}_f 0 1e9", f"V{t} {p['1']} {t}_d DC 0", f"R{t} {t}_d {t}_i 0.163")
        elif v in NMOS3:
            g, s, d = ("1", "3", "2") if v == "AOD2544" else ("1", "2", "3")
            self.add(f"V{t}d {p[d]} {t}_d DC 0", f"M{t} {t}_d {p[g]} {p[s]} {NMOS3[v]}")
        elif v in ("AO4421", "AO4266E"):
            self.add(f"V{t}d {p['5']} {t}_d DC 0", f"M{t} {t}_d {p['4']} {p['1']} M_{v}")
        elif v == "SI2325DS":
            self.add(f"M{t} {p['3']} {p['1']} {p['2']} M_SI2325")
        elif v == "AO3401A":
            self.add(f"V{t}d {p['3']} {t}_d DC 0", f"M{t} {t}_d {p['1']} {p['2']} M_AO3401A")
        elif v == "MMBT5551":
            self.add(f"Q{t} {p['3']} {p['1']} {p['2']} Q5551")
        elif v in ("BZT52C3V6", "BZT52C4V3"):   # soft knee: Zzt<=90 Ohm at 5 mA -> n=8 (worst), n=12 typ.
            vz = {"BZT52C3V6": 3.6, "BZT52C4V3": 4.3}[v]
            self.add(f"B{t} {p['1']} {p['2']} I = v({p['1']},{p['2']}) > 0 ? 5m*(min(v({p['1']},{p['2']}),9)/{vz})**{self.zn} : 0",
                     f"D{t} {p['2']} {p['1']} D_FWD", f"C{t} {p['1']} {p['2']} 300p")
        elif v == "BAT54S":
            self.add(f"D{t}a {p['1']} {p['3']} D_BAT54", f"D{t}b {p['3']} {p['2']} D_BAT54")
        elif v in ("SMCJ26CA", "SMCJ70CA"):
            m = "D_TVS26" if "26" in v else "D_TVS70"
            self.add(f"D{t}a {t}_m {p['1']} {m}", f"D{t}b {t}_m {p['2']} {m}", f"R{t} {t}_m 0 1e9")
        elif v in D2:
            self.add(f"V{t} {p['2']} {t}_a DC 0", f"D{t} {t}_a {p['1']} {D2[v]}")
        elif v == "TLC555IDR":
            self.add(f"B{t}q {t}_qi 0 V = v({p['4']}) < 1.1 ? 0 : (v({p['2']}) < v({p['8']})/3 ? 1 : (v({p['6']}) > v({p['5']}) ? 0 : (v({t}_q) > 0.5 ? 1 : 0)))",
                     f"R{t}q {t}_qi {t}_q 1k", f"C{t}q {t}_q 0 200p IC=0",
                     f"R{t}a {p['8']} {p['5']} 100k", f"R{t}b {p['5']} 0 200k",
                     f"B{t}o {t}_o 0 V = (v({t}_q) > 0.5 ? 1 : 0)*(v({p['8']})-0.1)", f"R{t}o {t}_o {p['3']} 60",
                     f"B{t}d {p['7']} 0 I = v({t}_q) > 0.5 ? 0 : v({p['7']})/10")
        elif v.startswith("INA228"):            # VBUS input 1 MOhm typ.; the alert latch is added by the scenario
            self.add(f"R{t} {p['8']} 0 1Meg")
        elif v.startswith("SY8089"):
            self.add(f"B{t} {t}_o 0 V = 0.6*(1+100/22)*min(max((v({p['4']})-3.0)/0.4,0),1)", f"V{t} {t}_o {t}_s DC 0", f"R{t} {t}_s p3v3_main 30m",
                     f"B{t}i {p['4']} 0 I = max(i(V{t}),0)*3.33/(0.9*max(v({p['4']}),3))")
        elif v.startswith("LM74700"):
            a, k, g = p["6"], p["4"], p["5"]
            self.add(f"B{t} {t}_t 0 V = 5.5*(1+tanh((v({a},{k})-0.004)/0.012))*0.5*(1+tanh((v({a})-3.2)/0.1))",
                     f"R{t} {t}_t {t}_d 1k", f"C{t} {t}_d 0 700p IC=0", f"E{t} {t}_g {a} {t}_d 0 1", f"R{t}g {t}_g {g} 5",
                     f"R{t}v {p['1']} 0 10Meg")
        elif v.startswith("TJA1021"):
            self.add(f"D{t} {p['7']} {t}_b D_4148", f"R{t} {t}_b {p['6']} 30k", f"B{t} {p['6']} 0 I = v({p['4']}) < 1.0 ? v({p['6']})/25 : 0",
                     f"B{t}r {p['1']} 0 I = v({p['6']}) < 0.45*v({p['7']}) ? v({p['1']})/60 : 0", f"C{t} {p['6']} 0 30p")
        elif v.startswith("LM51581"):
            if self.boost:
                self._boost(t, p)
            else:
                self.external.add(t)
        else:
            raise AssertionError(f"no SPICE model for {t} = {v}")

    def _boost(self, t: str, p: dict) -> None:
        """LM51581 (SNVSBZ7): gm 2 mS, VREF 1 V, SS 10 uA, ILIM 1.63/1.875/2.12 A, 440 kHz, UVLO 1.5 V, RDSON 133 mOhm."""
        en, fb, ss, comp, sw = p["6"], p["9"], p["10"], p["8"], p["13"]
        self.add(f"B{t}on {t}_on 0 V = 0.25*(1+tanh((v({en})-1.5)/0.02))*(1+tanh((v({p['3']})-3.2)/0.05))", f"R{t}on {t}_on 0 1k",
                 f"B{t}ss 0 {ss} I = v({t}_on)*5u*(1-tanh((v({ss})-3)/0.05)) - (1-v({t}_on))*v({ss})/100",
                 f"B{t}rf {t}_rf 0 V = 1-0.02*ln(1+exp(min(max((1-v({ss}))/0.02,-60),60)))",
                 f"B{t}ea 0 {comp} I = v({t}_on)*(180u*tanh(2m*(v({t}_rf)-v({fb}))/180u) - 180u*exp(min((v({comp})-2.6)/0.02,3)) + 180u*exp(min((1.0-v({comp}))/0.02,3))) - (1-v({t}_on))*v({comp})/1k",
                 f"R{t}co {comp} 0 10Meg", f"C{t}co {comp} 0 10p",
                 f"V{t}ck {t}_ck 0 PULSE(0 1 0 10n 10n 80n 2.2727u)", f"V{t}rmp {t}_rmp 0 PULSE(0 1 0 2.2u 30n 30n 2.2727u)",
                 f"V{t}sw {sw} {t}_sw DC 0",
                 # set/reset currents into a holding capacitor: smooth, no algebraic latch loop
                 f"B{t}rs {t}_rs 0 V = 0.5*(1+tanh((i(V{t}sw)-{{ILIM}})/0.02)) + 0.5*(1+tanh((1.1+0.19*i(V{t}sw)+0.05*v({t}_rmp)-v({comp}))/0.01)) + 0.5*(1+tanh((v({t}_rmp)-0.93)/0.01)) + (1-v({t}_on))",
                 f"B{t}l 0 {t}_l I = 2m*(v({t}_ck)*(1-min(v({t}_rs),1))*(1-v({t}_l)) - v({t}_rs)*v({t}_l))", f"C{t}l {t}_l 0 20p IC=0",
                 f"B{t}s {t}_sw 0 I = v({t}_sw)*(2e-7+7.5*0.5*(1+tanh((v({t}_l)-0.5)/0.12)))", f"C{t}oss {sw} 0 60p",
                 f"B{t}iq {p['3']} 0 I = 0.7m*v({t}_on)")

    # --- stimuli shared by the scenarios ---------------------------------------------------------------------------
    def buck5(self, load_a: float = 0.12) -> Deck:
        """U2 TPS54360B averaged peak-current-mode buck around the real R8/C8/R9/R10 and output caps."""
        return self.add(
            "Bea 0 buck5_comp I = 30u*tanh(350u*(0.8-v(buck5_fb))/30u) - (v(buck5_comp)>0 ? 30u*(exp((v(buck5_comp)-1.6)/0.02) > 50 ? 50 : exp((v(buck5_comp)-1.6)/0.02)) : v(buck5_comp)/1k)",
            "Rea buck5_comp 0 10Meg",
            "Bbk1 bk_a 0 V = 0.24*ln(1+exp(min((v(buck5_comp)-0.6)/0.02,60)))+1e-6", "Bbk2 bk_b 0 V = 0.2*ln(1+exp(min(max((v(vin_bus)-v(p5v_main))/0.15/0.2,-60),300)))+1e-6",
            "Bbk3 bk_i 0 V = v(bk_a)*v(bk_b)/(v(bk_a)+v(bk_b))*0.5*(1+tanh((v(vin_bus)-4.1)/0.05))",
            "Bbk 0 p5v_main I = v(bk_i)", "Bbi vin_bus 0 I = v(bk_i)*max(v(p5v_main),0)/(0.88*max(v(vin_bus),3))",
            f"Resp p3v3_main 0 {3.33 / load_a:.4g}", "Rled p5v_main 0 170")

    def rails(self, v5: float = 5.0) -> Deck:
        return self.add(f"Vp5 p5v_main 0 DC {v5}")

    def gpio(self, net: str, wave: str = "DC 0") -> Deck:
        k = net.lower().replace("_", "")
        return self.add(f"Vg{k} g{k} 0 {wave}", f"Rg{k} g{k} {net.lower()} 50")

    def quiet(self, *active: str) -> Deck:
        """Every base GPIO that gates power is low unless named active."""
        for g in ("ADAPT_VBUS_EN", "ADAPT_3V3_EN", "RLY_K1_WAKE", "WAKE_CC_EN", "PULSE_TRIG", "HV_SENSE_EN"):
            if g not in active:
                self.gpio(g)
        return self

    def relay_k1(self, coil_ohm: float = 237.0) -> Deck:
        return self.add(f"Rk1 p5v_main k1l {coil_ohm}", "Lk1 k1l k1_coil_n 60m", ".model SWK SW(Ron=0.1 Roff=1e9 Vt=3.5 Vh=0.5)",
                        "Sk1 vin_bus wake_k1_out p5v_main k1_coil_n SWK")

    def pack(self, volts: float | str, r: float = 0.08, l_h: float = 1.0e-6, wire: float = 0.012) -> Deck:
        """Pack behind its contacts on the adapter's P1/P2 lugs (or on the base dock when no adapter)."""
        pre = "a_" if self.brand else ""
        pos = "pack_pos" if self.brand else "pack_pos_raw"
        src = volts if isinstance(volts, str) else f"DC {volts}"
        if self.brand and self.copper:
            wire += sum(pulse_path(self.brand).values())
        return self.add(f"Vpk pk 0a {src}", f"Rpk pk pk1 {r + wire}", f"Lpk pk1 {pre}{pos} {l_h}", f"Rpkd pk1 {pre}{pos} 200",
                        f"Vpkn {pre}pack_neg 0a DC 0")

    def run(self, analysis: str, *, ilim: float = 1.875, uic: bool = False, opts: str = "", reltol: float = 2e-3) -> Raw:
        body = "\n".join(self.lines).replace("{ILIM}", str(ilim))
        for method in ("gear", "trap"):
            text = (f"* {self.brand}\n{MODELS.replace('{VTN}', str(self.vtn))}\n{body}\n"
                    f".options rshunt=1e9 gmin=1e-10 reltol={reltol} abstol=1e-9 vntol=1e-5 itl4=200 itl1=500 method={method} {opts}\n"
                    f"{analysis}{' uic' if uic else ''}\n.end\n")
            with tempfile.TemporaryDirectory() as d:
                (Path(d) / "a.cir").write_text(text)
                r = subprocess.run(["ngspice", "-b", "-r", f"{d}/a.raw", f"{d}/a.cir"], capture_output=True, text=True, timeout=560, check=False)
                out = r.stdout + r.stderr
                if r.returncode == 0 and (Path(d) / "a.raw").exists() and "aborted" not in out:
                    return Raw((Path(d) / "a.raw").read_bytes())
        # not an AssertionError: a crashed simulation must never satisfy an xfail
        raise SimulationError("\n".join(x for x in out.splitlines() if "Reference" not in x and "branch" not in x)[-1800:])


class SimulationError(RuntimeError):
    pass


class Raw:
    def __init__(self, data: bytes):
        head, _, body = data.partition(b"Binary:\n")
        h = head.decode()
        nv, npt = (int(re.search(rf"No\. {k}: *(\d+)", h)[1]) for k in ("Variables", "Points"))
        cplx = "complex" in re.search(r"Flags: *(.*)", h)[1]
        names = [ln.split()[1].lower() for ln in h.split("Variables:\n")[1].strip().splitlines()[:nv]]
        a = np.frombuffer(body, dtype=np.complex128 if cplx else np.float64)
        npt = len(a) // nv
        self.d = dict(zip(names, a[:npt * nv].reshape(npt, nv).T))
        self.x = self.d[names[0]].real

    def v(self, a: str, b: str | None = None) -> np.ndarray:
        g = lambda k: 0 if k == "0" else self.d[f"v({k.lower()})"]
        return g(a) - (g(b) if b else 0)

    def i(self, src: str) -> np.ndarray:
        return self.d[f"i({src.lower()})"]

    def at(self, w: np.ndarray, t: float) -> float:
        return float(np.interp(t, self.x, w))

    def win(self, w: np.ndarray, t0: float, t1: float) -> np.ndarray:
        return w[(self.x >= t0) & (self.x <= t1)]

    def avg(self, w: np.ndarray, t0: float, t1: float) -> float:
        k = (self.x >= t0) & (self.x <= t1)
        return float(np.trapezoid(w[k], self.x[k]) / (self.x[k][-1] - self.x[k][0]) if hasattr(np, "trapezoid") else np.trapz(w[k], self.x[k]) / (self.x[k][-1] - self.x[k][0]))
