# CellBridge — Universal 0–75 V Battery Diagnostic, Safe-Wake & BMS Service Instrument

> **One rugged vertical-stack garage instrument + keyed swappable brand cartridges** for diagnosing, health-gated soft-lockout resetting, load-IR testing, and externally rebalancing cordless power-tool & vacuum batteries — engineered from Rev A for **12 V, 18 V/20 V, 36 V/40 V, and 56 V/60 V+ (up to 75 V DC)** ecosystems.

## Visual Hardware, Vertical-Stack CAD & 200% All-Layer PCB Views

### 1. Vertical-Stack Architecture (`Top: Base Console -> Mid: Keyed Adapter -> Bottom: Battery Pack`)
![Vertical Stack Assembly](docs/assets/cellbridge_stack_assembly.svg)

### 2. Aligned Top Console Face (2.8" 320×240 IPS LCD + Hidden 0.40 mm Skin LEDs + 3× C-Shaped Buttons)
![2.8-inch IPS LCD Console Face](docs/assets/cellbridge_lcd_2_8in_ui.svg)
![Base Console Enclosure Engineering Sheet](docs/assets/cellbridge_enclosure_sheet.svg)
![Swappable Vertical-Stack Brand Cartridges](docs/assets/cellbridge_adapters_sheet.svg)

### 3. 4-Layer KiCad 10 PCB (200% Zoom — All 4 Copper Layers + KLC Silkscreen)
![All 4 PCB Layers Sheet](docs/assets/pcb_all_layers_sheet.svg)

- Individual 200% SVGs: [Top `F.Cu + F.SilkS`](docs/assets/pcb_top.svg) · [Bottom Mirrored `B.Cu + B.SilkS`](docs/assets/pcb_bottom.svg) · [Inner 1 `In1.Cu` GND Plane](docs/assets/pcb_in1_gnd.svg) · [Inner 2 `In2.Cu` Power & Signal](docs/assets/pcb_in2_pwr.svg)

---

## Why CellBridge Exists (Replacing 5 Passive Dongles + Paperclip Hacks)

| Capability | Typical Passive Dongles (`OBI` / `PowerDiag` / `Nabla`) | **CellBridge Rev A** |
|---|---|---|
| **Multi-Brand Coverage** | Single brand per dongle | **1 Universal Base + Keyed Swappable Cartridges** (`DS28E07` Auto-ID) |
| **Voltage Envelope** | 18 V–20 V only | **0–75 V DC ready from Rev A** (DeWalt 60 V FlexVolt, EGO 56 V, Makita XGT 40 V, HiKOKI 36 V) |
| **Voltage Step-Up** | None or fragile base boost | **External 12–24 V XT60 input** (USB-C never back-feeds!) + **vendor-local >24 V boost inside HV cartridges** |
| **Active Load IR Test** | Open-circuit voltage only (misses fake/weak cells) | **Up to 10 A short-pulse e-load** catches dead cells that read 4.1 V idle |
| **Li-Ion Fire Protection** | Software-only or blind reset | **Non-bypassable `SafetyHealthGate` + hardware window comparator** refuses cells `< 2.50 V` (copper-dendrite fire guard) |
| **Anti-Brick EEPROM Guard** | Direct overwrite | **Mandatory CRC-32 `SnapshotVault`** (`W25Q128JV` 16 MB NOR) + automatic rollback on mismatch |
| **Garage UI** | Laptop + CH340 drivers + Windows Defender warnings | **Standalone recessed 1.3" OLED + 3 living-hinge buttons + RGB lightbar + zero-app offline ESP32-S3 WebUI** |

---

## Supported Ecosystems (10 Declarative Vendor Packs)

| Ecosystem | Voltage | Telemetry | External Balance | Soft-Lockout Reset | Honest Technical / Legal Notes |
|---|---:|:---:|:---:|:---:|---|
| **Makita LXT 18V** | 18 V (5S) | Full 1-Wire | Internal bleed only | **Yes** (HC908 / STM32 Star) | Renesas F0513 & blown chemical fuses flagged **read-only** |
| **Milwaukee M18** | 18 V (5S) | Full J1/J2 UART | Internal clip option | Read-only PF | `12 V` J2 TX inside cartridge (`<480 ms` avoids dumb-charge log) |
| **HiKOKI / Hitachi MultiVolt** | 18 / 36 V | Full Serial | No | **Yes** (Verified) | Local `24 V -> 42 V` boost inside cartridge |
| **DeWalt 20V MAX / XR** | 20 V (5S) | Analog `C1–C4` | **Yes** (Hands-off 5S) | N/A (Passive BMS) | Best external per-cell balancer (`<= 50 mA` tap limit) |
| **DeWalt 60V FlexVolt** | 60 V (15S) | Analog + Interlock | **Yes** (Interlocked) | N/A | **Mechanical slide-switch interlock boss** prevents `C1–C3` bricking |
| **Bosch 18V Pro / Classic** | 18 V (5S) | Analog `C1–C4` | **Yes** (Classic) | No (ProCORE RO) | Reuses 5S external tap balancer |
| **Makita XGT 40V** | 36–40 V (10S) | 9600 8E1 UART | No | Read-only (unverified) | HV-clamped `TR` front end blocks 33 V clone lines |
| **Dyson V6 / V7 / V8 / V10–V15** | 21.6–29.5 V | Telemetry + Drift | **Yes** (6S Probe) | No (OEM locked) | Diagnoses 32-red-blink drift & guides `FW-Dyson-BMS` service |
| **EGO 56V ARC** | 56 V (14S) | HV 1-Wire | No | Read-only | Rev A 0–75 V ready; local `24 V -> 60 V` boost in cartridge |
| **Hilti Nuron B22** | 21.6 V (6S) | Passive CAN-FD/NFC | No | **NEVER (Legal Guard)** | Strictly read-only passive telemetry & load IR — zero Fleet lock bypass |

---

## Digital Verification Evidence (Docker-First — Zero Host Tool Dependencies)

> **Stage Status:** `STAGE_1_PROTOTYPE_AND_VERIFICATION` — All digital EDA, CAD, Firmware, and Software gates pass inside pinned Docker containers (`scripts/drun.py`). **Physical EVT fabrication, bench measurements (`bench/results/`), and CE/EMC lab testing are NOT yet performed** — do not claim CE certification or physical validation until EVT boards are tested on real battery packs.

| Domain | Command (`scripts/drun.py`) | Verified Result |
|---|---|---|
| **Schematics + SPICE** | `python3 scripts/drun.py eda "pytest -q hardware/tests/"` | **8/8 PASS** (`schematic_erc_audit` **0 FAILs**, ngspice 75 V divider, 9.06 A pulse load & all 5 tap-scaled bleed resistors `<= 0.185 W`) |
| **4-Layer KiCad 10 PCB** | `python3 scripts/drun.py eda "python3 hardware/eda/build_pcb.py && python3 hardware/eda/release.py"` | **244 parts placed (CP-SAT)**, **DRC = 0**, **Unrouted = 0**, `3793` traces, `462` vias, `0.50 mm` HV clearance, `jlc_cpl_audit` **235 SMT parts / 0 FAILs** |
| **3D CadQuery Enclosure + 5 Adapters** | `python3 scripts/drun.py cad "pytest -q mechanical/tests/"` | **4/4 PASS** — 5-part Base Exo-Armor + 5 Brand Cartridges (`Solids=1`, `0.0 mm³` interference, unobstructed XT60/14P bulkhead ports, `0` SVG text overlaps) |
| **C++17 SOLID Firmware** | `python3 scripts/drun.py fw "cmake --build firmware/build_host && ./firmware/build_host/cellbridge_tests"` | **5/5 ASan/UBSan PASS** (9 vendor protocols, auto-generated `PinMap.hpp`, `dV/dt` & UID-bound vault), **Cortex-M7 `-Werror` = 6.7 KB Flash / 0 B BSS** |
| **Companion Workbench + HIL + WebUI** | `python3 scripts/drun.py lint "pytest -q software/tests/ && ruff check software/ mechanical/ hardware/tests/ scripts/drun.py scripts/gen_pinmap.py"` | **3/3 PASS + ruff clean**, 10 YAML vendor packs, gzipped ESP32-S3 offline `WebAssets.hpp` |
| **Pre-EVT Multi-Agent Gate Review** | `product/reviews/gate-S1-2026-12-21.md` | **4 Independent Specialists** (Adversarial HW, Supply Chain, Compliance/Legal, Finance/GTM) — all 8 initial `FAIL`s remediated & re-verified; **CONDITIONAL-GO for EVT-5 Lab Prototype** |

---

## Repository Structure

```text
├── hardware/
│   ├── product/spec.yaml                # 0-75V Rev A Electrical + Mechanical SSOT
│   ├── eda/                             # SKiDL Base + HV Adapter, CP-SAT, FastRoute, Release
│   ├── releases/evt-reva/board/         # Gerbers ZIP, JLCPCB BOM & CPL (0 FAILs), SVGs
│   └── tests/                           # Schematic ERC, SPICE, DRC=0, Copper & Release tests
├── mechanical/
│   ├── cad/                             # CadQuery Base Exo-Armor, 5 Brand Adapters, HLR Drawings
│   ├── drawings/                        # Color-coded HLR SVG Engineering Sheets
│   └── tests/                           # Single-solid, zero-overlap, isInside() & cad_audit tests
├── firmware/
│   ├── include/cellbridge/              # SOLID HALs, SafetyHealthGate, SnapshotVault, 9 Protocols
│   ├── src/                             # Hardware-independent C++17 core + thin main.cpp
│   └── tests/                           # Native ASan/UBSan suite
├── software/
│   ├── vendors/                         # 10 declarative YAML brand capability packs
│   ├── cellbridge/                      # Strictly-typed Workbench + Multi-Vendor HIL Simulator
│   └── webui/                           # Zero-CDN ESP32-S3 Offline WebUI + gzip packer
├── product/                             # state.yaml, economics.yaml, reviews/
├── docs/                                # System architecture, OBI comparison, Legal Risk Register
└── compose.yaml & scripts/drun.py       # Pinned Docker EDA / CAD / FW / Lint containers
```

## License

Dual-licensed to match `LICENSE.md`: Hardware under **CERN-OHL-S v2**; Firmware & Software under **GPL-3.0-or-later**; Documentation under **CC-BY-SA-4.0**. See `LICENSE.md`.
