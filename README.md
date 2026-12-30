# CellBridge Rev B — Universal 0–70 V Battery Diagnostic, Safe-Wake & BMS Service Instrument

> **One compact `105 × 66 × 30 mm` Smart-Edge Base Console + keyed `STM32G031` swappable brand cartridges** for diagnosing, health-gated soft-lockout resetting, `<= 25 ms` hardware-guarded load-pulse resistance check, and brand-encapsulated cell balancing across **12 V, 18 V/20 V, 36 V/40 V, and 56 V/60 V FlexVolt (up to 70 V DC)** cordless battery ecosystems.

## Quickstart (Docker-First — Zero Host Tool Dependencies)

```bash
# 1. Rebuild & verify Rev B Base PCB + all Smart-Edge Adapter PCBs (KiCad 10 + FastRoute + ngspice)
docker compose run --rm -T -e JLC_LIVE=0 eda "board circuits && board release && python3 -m pytest hardware/tests -q"

# 2. Rebuild & verify Compact IP54-Hardened Base + 5 Bolted Adapter Enclosures (CadQuery)
docker compose run --rm -T cad "python3 -m pytest mechanical/tests -q"

# 3. Build & run C++17 Firmware ASan/UBSan test suite in the shared firmware image
docker compose run --rm -T fw "bash scripts/fw_build.sh host"

# 4. Run Companion Workbench + Multi-Vendor HIL Simulator tests & lint
docker compose run --rm -T eda "python3 -m pytest software/tests -q" && docker compose run --rm lint check .
```

---

## Visual Hardware & Vertical-Stack CAD

### 1. Vertical-Stack Architecture (`Top: Base Console -> Mid: Keyed STM32G031 Cartridge -> Bottom: Battery Pack`)
![Vertical Stack Assembly](docs/assets/cellbridge_stack_assembly.svg)

### 2. Compact Console Face (2.4" 320×240 IPS LCD + 3× Hidden 0.40 mm Skin LEDs + 3× Spring-Lever Buttons)
![2.4-inch IPS LCD Console Face](docs/assets/cellbridge_lcd_2_8in_ui.svg)
![Base Console Enclosure Engineering Sheet](docs/assets/cellbridge_enclosure_sheet.svg)
![Swappable Vertical-Stack Brand Cartridges](docs/assets/cellbridge_adapters_sheet.svg)

### 3. Boards (Raytraced From the Released Layouts, One Scale)

| Board | Top | Bottom |
|---|---|---|
| Base, 4 layers | ![Base, 4 layers, top](docs/images/cellbridge_base-top.png) | ![Base, 4 layers, bottom](docs/images/cellbridge_base-bottom.png) |
| Makita LXT | ![Makita LXT, top](docs/images/adapter_makita_lxt-top.png) | ![Makita LXT, bottom](docs/images/adapter_makita_lxt-bottom.png) |
| Milwaukee M18 | ![Milwaukee M18, top](docs/images/adapter_milwaukee_m18-top.png) | ![Milwaukee M18, bottom](docs/images/adapter_milwaukee_m18-bottom.png) |
| HiKOKI MultiVolt | ![HiKOKI MultiVolt, top](docs/images/adapter_hikoki_multivolt-top.png) | ![HiKOKI MultiVolt, bottom](docs/images/adapter_hikoki_multivolt-bottom.png) |
| DeWalt 20V | ![DeWalt 20V, top](docs/images/adapter_dewalt_20v_60v-top.png) | ![DeWalt 20V, bottom](docs/images/adapter_dewalt_20v_60v-bottom.png) |
| Makita XGT | ![Makita XGT, top](docs/images/adapter_makita_xgt-top.png) | ![Makita XGT, bottom](docs/images/adapter_makita_xgt-bottom.png) |

---

**Building one?** Follow [Assembly and first power-up](docs/assembly.md).

---

## Why CellBridge Rev B Exists (Smart-Edge Brand Isolation)

| Capability | Typical Passive Dongles (`OBI` / `PowerDiag` / `Nabla`) | **CellBridge Rev B (Smart-Edge)** |
|---|---|---|
| **Multi-Brand Architecture** | Single brand per dongle | **Single-MCU `ESP32-S3-WROOM-1-N16R2` Base + `18P` Vertical I²C Dock + `STM32G031F8P6` Brand Cartridges** (100% brand isolation; unbrickable `about 2 s` ST `AN4221` in-dock I²C flashing — zero ST-Link!) |
| **Voltage & Surge Envelope** | 18 V–20 V only | **0–70 V DC continuous** (`2 A` `250 V` fuse, `SMCJ70CA` `113 V` max clamp, `150 V` HV FETs) |
| **Power** | None or fragile base boost | **USB-C (`5 V`) + `12–24 V` `5 A` DC barrel jack** (`AO4421` `-60 V` switches) |
| **Hardware-Guarded Pulse IR** | Open-circuit voltage only | **Load pulse of about `0.5 A` (18 V pack) to `1.7 A` (63 V), hard-capped at ~`5.2 ms` by a `TLC555IDR` monostable, with the voltage drop read by an `INA228` as approximate pack resistance (not yet calibrated on hardware)** + `2N7002` `5 V` level-shifted trigger + `INA228 ALERT` hard reset |
| **Li-Ion Fire Protection** | Software-only or blind reset | **Non-bypassable `SafetyHealthGate`** refuses cells `< 2.50 V` (copper-dendrite fire guard), shorted groups, or out-of-window temps (`5–45 °C`) |
| **Anti-Brick EEPROM Vault** | Direct overwrite | **Mandatory CRC-32 `SnapshotVault`** (`MD25Q128SIG` `16 MB` NOR) + automatic rollback |
| **Garage Console + WebUI** | Laptop + USB drivers | **Standalone `2.4"` SPI IPS LCD (`GMT024-08`) + 1-pin `ADC1` 3-button ladder + hidden RGB LEDs + offline `ESP32-S3` Wi-Fi WebUI + IP54 workshop sealing kit** |

---

## Supported Ecosystems (7 Declarative Vendor Packs)

> The table shows what each cartridge is designed for. The firmware of the base cannot exchange data with any pack yet, and it refuses wake, pulse and balance on real hardware. See [what is missing](firmware/README.md).

| Ecosystem | Voltage | Telemetry | External Balance | Soft-Lockout Reset | Honest Technical / Legal Notes |
|---|---:|:---:|:---:|:---:|---|
| **Makita LXT 18V** | 18 V (5S) | Full 1-Wire | Internal bleed only | **Yes** (HC908 / STM32 Star) | Full 6-pin `DC18RC` charger block; Renesas F0513 & blown pyro-fuses flagged **read-only** |
| **Milwaukee M18** | 18 V (5S) | J1/J2 serial data | Internal clip option | Read-only | The cartridge drives J2 at the pack's own voltage and keeps it low when idle, so the pack logs no charge. The charge contact stays unwired |
| **HiKOKI / Hitachi MultiVolt** | 18 / 36 V | Serial data (T, V, LS, LD) | No | Not proven on a pack | Press the pack's charge-level button first. The terminal part and the resistances of the contacts must be measured before ordering this cartridge |
| **DeWalt 20V MAX / XR** | 20 V (5S) | Analog `C1–C4`, `TH` | **Yes** (Cartridge-local 5S) | N/A (Passive BMS) | `C1–C4` sensing with `<= 10 mA` bleed inside the cartridge |
| **DeWalt 60V FlexVolt** | read as 20 V (5S) | As 20V MAX | As 20V MAX | N/A | The pack switches to 60 V only inside a 60 V tool, so here it shows its 20 V state |
| **Makita XGT 40V** | 36–40 V (10S) | Serial data on `TR` (9600 baud, 8E1) | No | Not planned before tests on a pack | Published testers read model, charge count, capacity, two temperatures and all ten cell voltages. The size of the terminal block must be measured before the case parts of this cartridge are printed |
| **EGO 56V ARC** | 56 V (14S) | HV 1-Wire | No | Read-only | Future cartridge |

**Not supported:** Bosch and Dyson, because their packs give too little to read, and Hilti, because no published source describes how its packs talk. See [why](docs/architecture/system-architecture.md#bosch-dyson-and-hilti).

---

## Digital Verification Status

> **Stage Status:** `STAGE_1_PROTOTYPE_AND_VERIFICATION` — All EDA, CAD, Firmware, and Software suites run in the shared, pinned Docker images of `compose.yaml`. **Physical EVT-5 fabrication, real-pack bench measurements (`bench/results/`), caliper verification of the 5 OEM terminal blocks, and accredited EU CE (RED/EMC/EN 61010-1) testing have NOT yet been performed.**

## Repository Structure

```text
├── hardware/
│   ├── product/spec.yaml                # Rev B 0-70V Electrical + Mechanical SSOT
│   ├── circuits/                        # SKiDL circuits of the base and the 5 adapters
│   ├── layout/revb/                     # Finished KiCad boards
│   ├── scripts/                         # Routing, silkscreen and the export for the enclosure
│   ├── releases/evt-reva/               # Order files per board, enclosure, parts lists
│   └── tests/                           # Schematic ERC, ngspice (70V + TLC555 trigger), DRC = 0 and JLCPCB pin-for-pin tests
├── mechanical/
│   ├── cad/                             # Compact 105x66x30 mm Base, 18P Blanking Plug, 5 Bolted Adapters
│   ├── drawings/                        # Color-coded HLR SVG Engineering Sheets
│   └── tests/                           # Fit, docking, screws, buttons, drawings
├── firmware/
│   ├── include/cellbridge/              # PinMap.hpp, II2cBus, Stm32An4221Flasher, SmartAdapterProxy, ButtonLadder
│   └── tests/                           # Native C++17 ASan/UBSan suite (built in Docker /tmp/fw-build)
├── software/                            # 10 YAML brand packs, Companion Workbench, HIL Simulator & WebUI
├── product/                             # state.yaml, economics.yaml, dated gate-review & sealing audits
└── compose.yaml                         # Shared images from hardware-toolchains, pinned by digest
```

## License

Dual-licensed per `LICENSE.md`: Hardware under **CERN-OHL-S v2**; Firmware & Software under **GPL-3.0-or-later**; Documentation under **CC-BY-SA-4.0**.
