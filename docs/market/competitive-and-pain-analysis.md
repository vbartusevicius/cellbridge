# CellBridge — Competitive, OBI Ecosystem & User-Pain Analysis

*Compiled 2026-12-21 from public reverse-engineering repositories, repair forums (EEVblog, Garage Journal, DIY Solar Forum, Festool Owners Group, MyPower.cz, Badcaps, Candle Power Forums), and live retail listings.*

## 1. Software-Lock Severity Across Major Cordless Battery Brands

| Severity | Brand / Platform | Lock Mechanism | Verified User Failure Mode |
| --- | --- | --- | --- |
| **Extreme** | **Hilti Nuron (B22)** | Remote cloud/charger kill-switch via ON!Track CDM (~10 cycles after exchange/stolen report) + epoxy-potted STM32F091/CAN-FD/ST25DV04KC NFC BMS | Healthy 8 mΩ 21700 cells in B22-255 drift out of balance; red blinking LED bricks €100–€300 packs. **Legal red line:** fleet packs are Hilti-owned leased assets — CellBridge supports passive CAN/NFC read-only triage only, never Fleet unlock. |
| **Extreme** | **Ryobi 18V & 40V (TTI)** | Single-byte NXP MCU firmware lockout on 18V `PBP005` (>0.15 V drift); post-2021 40V adds SWD CRP + deliberate discharge of all cells to 0 V through two 750 Ω resistors | Badar's Workshop (Aug 2025) proved **65% of "dead" eBay PBP005 packs had completely healthy balanced cells**. CellBridge documents honest internal JTAG/balance workshop service for 18V; flags 40V CRP as unsupported externally. |
| **High** | **Makita LXT 18V** (& XGT 40V) | "3-strike" EEPROM lockout triggered by Cell 1 parasitic standby drain (<2.5 V) + firmware-blown chemical fuse; Renesas F0513 / RL78 RAJ240080DFP resist external unlock | Highest global DIY complaint volume ("Christmas lights" red/green blinking). Users forced to swap in untrusted €5 AliExpress clone BMS boards. CellBridge supports full telemetry on all gens + health-gated reset on HC908 & STM32 Star/"B" packs. |
| **High** | **Dyson V6 / V7 / V8 / V10–V15** | Omitted balancing resistors on unpopulated PCB footprints; MCU drains 1 cell; permanent brick ("32 red flashes") at >300 mV imbalance | Huge right-to-repair backlash (`FW-Dyson-BMS`). CellBridge supports 6S–8S balance/sense diagnostics and safe internal/cartridge balancing & open-firmware service guidance. |
| **High (Hidden)** | **Milwaukee M18 (TTI)** | Pre-Forge packs contain BQ76925 balancing hardware but **balancing is disabled in firmware**; 50+ hidden fault/over-temp counters used to deny warranties; empty packs require charger handshake to unlock tool output | #1 complaint: €200–€300 High Output 8.0 / 12.0 Ah packs stall at 2–3 bars with healthy 21700 cells drifted 3.5 V vs 4.1 V. Users rig sketchy alligator clips + RC chargers. CellBridge gives full J1/J2 telemetry + safe internal balance harness. |
| **Medium** | **Parkside Smart (PAPS 204/208)** | `HP201202` MCU latches permanent emergency state disabling internal balancers; Tuya BT7L module frequently shorts | Healthy 5 mΩ 21700 cells stranded by smart BMS latch. CellBridge provides IR/capacity triage + internal balance harness. |
| **Medium** | **Festool BP 18 (4.0 HPC-ASI)** | Not boobytrapped on cell replacement, but early `v7` firmware caused false charging lockouts & 45–61% SoC caps; Samsung 40T cells fail early; wired 3-pin bus undecoded | CellBridge scans passive BLE `0xFE39` adverts to flag `v7` packs for free official `v15` resurrection + runs under-load IR test to catch collapsing 40T cells. |
| **Open / Repairable** | **HiKOKI BSL/MultiVolt**, **DeWalt 20V XR**, **Bosch 18V Classic**, **Metabo LiHD** | HiKOKI has lockouts + pyro-fuse but open external reset; DeWalt 20V & Classic Bosch 18V expose `C1–C4` cell taps directly (FlexVolt 60V adds hazardous C1–C3 mechanical switch); Metabo has no cycle lockout | CellBridge delivers full external 5S balancing on DeWalt 20V & Bosch 18V, full telemetry + reset on HiKOKI 18V/36V, and safe slide-switch interlocked handling on FlexVolt 60V. |

## 2. How Existing OBI / Diagnostic Tools Work — and Their Limitations

| Tool | Price | What It Does | Critical Limitations CellBridge Solves |
| --- | --- | --- | --- |
| **Makita BTC04 (OEM)** | €216–€346 | Makita LXT/XGT telemetry readout only | Single brand, expensive, **cannot clear lockouts**, zero power/load/balance hardware. |
| **`mnh-jansson/open-battery-information` (OBI)** | Free DIY (Arduino + browser) | Makita LXT 1-Wire telemetry + STM32 unlock; separate `m18-protocol` repo for M18 | DIY breadboard/wiring friction, Windows Defender Trojan false positives (`#179`), CH340 driver issues, no unified multi-brand body, **zero power/load/balancing stage**. |
| **`TheRepairforge/PocketOBI` / `PocketOBI-BSL`** | Free DIY (ESP32-C3 + CYD TFT) | Standalone handheld readers (separate repo & build per brand: LXT, BSL, planned XGT) | No ready-made commercial unit, PolyForm Noncommercial license, separate hardware per brand, DIY screen calibration/driver bugs, **comms-only (no IR load, no safe wake, no balancing)**. |
| **`PowerDiag` (Amazon) / `Nabla` M18 Board** | $30–€120 **per brand** | Single-brand passive reader/reset dongle (HiKOKI D1H SE, Makita BTC04 clone, M18 board) | Forces buying 4–5 separate gadgets for mixed fleets; **zero load-IR testing** (cannot detect fake cells or weak high-IR cells), **zero safe pre-charge wake**, **zero cell balancing**, no onboard backup vault. |

## 3. CellBridge Rev B Differentiators (Why Workshops, Fleets & Pros Upgrade)

1. **One Rugged `0–70 V DC` Universal Base + Smart-Edge `STM32G031` Brand Cartridges:** Replaces 5+ fragile single-brand dongles with one compact `105 × 66 × 30 mm` IP54-hardened garage instrument covering 12 V through 60 V FlexVolt / 56 V EGO packs over an unbrickable `18P` I²C dock (`ST AN4221` auto-flashing in `< 1.5 s`).
2. **Active Power Hardware (Missing From Every Existing OBI Tool):**
   - A short load pulse (about `0.5 A` at 18 V, hardware-capped at ~5.2 ms) gives an approximate pack resistance for comparing packs of the same type; the resolution on real packs is unproven.
   - Hardware-gated `<= 85 mA` `K1` safe pre-charge wake (+ cartridge-local `42.5–50.2 V` HV boost for HiKOKI/DeWalt) replaces dangerous wire-jumping between live packs.
   - Cartridge-encapsulated external `5S/6S` cell-tap balancing (DeWalt 20V, Bosch 18V, Dyson 6S) + Universal Internal Balance Harness for opened Milwaukee M18 HO / Festool / Metabo packs.
3. **Standalone Garage Verdict + Zero-App Browser Workbench:** Flush-lensed **`2.4"` SPI IPS LCD (`240×320`)** + 3× hidden through-plastic RGB LEDs + 3× C-shaped living-hinge buttons works without a phone/PC; joining the `ESP32-S3-N16R2` Wi-Fi AP or plugging USB-C opens the full live dashboard and printable **Battery Health Certificate (PDF/JSON)** for used-battery sales, fleet culling, and warranty disputes.
4. **Hardware Safety Interlock + `16 MB` Onboard Snapshot Vault:** Mandatory CRC-32 pre-write EEPROM backup (`W25Q128`) + non-bypassable cell health gate (`>= 2.50 V/cell`, `ΔV` & temp verified) prevents garage fires and accidental BMS bricking.
