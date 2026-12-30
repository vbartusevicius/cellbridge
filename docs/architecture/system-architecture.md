# CellBridge Rev B — Smart-Edge System & 18-Pin Vertical I²C Dock Architecture

## 1. Architectural Partitioning: Single-MCU `0–70 V` Base + Brand-Encapsulated `STM32G031` Cartridges

CellBridge Rev B enforces **100% hardware and firmware brand isolation**:
- **Universal Base Console (`105 × 66 × 30 mm`, `86 × 54 mm` 4L PCB, `149` SMT parts, `0805` SMDs):** Owns *only* the universal `0–70 V DC` power path (`2 A` `250 V` fuse, `SMCJ70CA`, `10 mΩ` Kelvin `INA228`), `V_pack / 37.7 Ω` load pulse, hardware-capped at ~5.2 ms (`TLC555IDR` + `Q13` + `150 V` `AOD2544`), `<= 85 mA` `K1` safe-wake pre-charge, `2.4"` IPS LCD + 1-pin `ADC1` 3-button ladder + hidden RGB LEDs, `16 MB` `MD25Q128SIG` Snapshot Vault, `ESP32-S3-WROOM-1-N16R2` Wi-Fi/USB-C Web-UI, and the universal **`18P` (`2×9`) vertical blind-mate I²C dock**. It knows **nothing** about DeWalt `C1–C4`, Makita 1-Wire timing, Milwaukee `12 V` J2, or HiKOKI `42 V` boost.
- **Swappable Brand Adapter Cartridge (`60 × 38 mm` or `64 × 42 mm` 2L PCB inside 2-piece bolted shell):** Each brand cartridge runs its own **`STM32G031F8P6` (`C529334`) + `M24C02` (`C7562`)** acting as a standardized CRC-8 I²C slave to the Base and encapsulates 100% of that brand's OEM terminal block, voltage boost, protocol transceiver, cell-tap balancing, and mechanical interlocks.

```mermaid
flowchart TB
  PWR["Dual SELV Power<br/>USB-C 5V + DC Jack 12-24V 5A<br/>(AO4421 -60V Ideal-OR)"] --> REG["Power Tree<br/>TPS54360B 5.035V · SY8089 3.33V"]
  MCU["ESP32-S3-WROOM-1-N16R2 (Quad PSRAM)<br/>SafetyHealthGate · Wi-Fi / USB-C WebUI<br/>16MB MD25Q128 Snapshot Vault"] --> UI["2.4in SPI IPS LCD (GMT024-08)<br/>1-Pin ADC1 3-Button Ladder<br/>3x Hidden SK6805 LEDs"]
  MCU --> GUARD["Hardware Safety Guard<br/>TLC555IDR + Q13 5V Trigger (~5.2 ms Hard Cap)<br/>INA228 ALERT_N -> Pin 4 RESET"]
  GUARD --> LOAD["0-70V Power Front-End<br/>2A 250V Fuse · SMCJ70CA (113V Clamp)<br/>AOD2544 150V Load Pulse · K1 <=85 mA Wake<br/>10 mOhm Kelvin Shunt + INA228 (I2C0)"]
  MCU --> DOCK["Keyed 18P (2x9) Vertical Blind-Mate I2C Dock (J1, C42372517)<br/>PACK+/- + Dual 70V NC Guards + Switched VBUS/3V3<br/>I2C_DOCK + NRST + BOOT0 + INT_N"]
  LOAD --> DOCK
  DOCK --> CART["Swappable Brand Cartridge (STM32G031F8P6 + M24C02)<br/>100% Brand-Local OEM Block, Boost, Transceivers, Interlocks & Balance<br/>Unbrickable <1.5s In-Dock Flashing via ST AN4221 (I2C 0x56)"]
```

---

## 2. Universal `18P` (`2×9`) Vertical Blind-Mate I²C Dock Pinout (`J1`: base header `C42372517`, adapter socket `C22373914`)

Base PCB `J1` (`B.Cu`) mates straight down (`-Z`) onto Adapter PCB `J1` (`F.Cu`) with `< 0.05 mm` 1:1 pin-for-pin alignment:

| Pins | Net | Voltage / Rating | Role |
|---|---|---|---|
| **1–3** | `PACK_POS_RAW` | `0–70 V DC` continuous (`2 A` `250 V` fuse) | Main `B+` (`3×` parallel pins) → Base `F1`, `SMCJ70CA`, load pulse & `K1` safe-wake |
| **4–5** | **NC Guard #1** | High-voltage creepage barrier | Unconnected `PACK+ ↔ PACK−` isolation pins |
| **6–8** | `PACK_NEG` | `0–0.2 V` Kelvin return | Main `B−` (`3×` parallel pins) → Base `10 mΩ` `INA228` low-side Kelvin shunt |

**INA228 sign convention (Rev B fix):** `IN+ = GND` (own line from the shunt pad through `R72`), `IN- = PACK_NEG`. Discharge/pulse current (flowing `GND → PACK_NEG` through `R39`) reads **positive**; charge/wake current reads **negative**. `Q2` source sits on `GND` so the load pulse traverses the shunt and the INA228 SOL alert can cut the `TLC555` pulse. The firmware driver (`ina228.cpp`) programs the alert limit (~`25 mV` = `2.5 A` across `10 mΩ`); the monostable window is now `~5.2 ms` (was `24.2 ms`, `R28 = 4.7 kΩ × 1 µF → 1.1·R·C = 5.17 ms`), within which the `~1.1 ms` INA228 conversion must be sampled. **Pulse duty limit:** the 8× parallel `SR2512JK-7W300RL` (`C20167104`, 2 W pulse-rated 2512) bank dissipates `18.75 W` per resistor for the `5.17 ms` shot at `75 V` (SR2512 pulse curve ≈ `50 W` @ 5 ms → `2.7×` margin). Single-shot only — firmware enforces a **minimum 30 s pause between pulses** (`<= 0.017 %` duty) so the bank's average temperature stays in rating; no back-to-back retriggering.
| **9–10** | **NC Guard #2** | `EN 61010-1` HV ↔ SELV barrier | Unconnected isolation barrier between battery power and logic bay |
| **11** | `SGND` | `0 V` | Clean logic & analog ground reference |
| **12** | `ADAPT_VBUS` | `5 V` or `12–24 V` (`1.5 A` PPTC, `AO4421` switched) | Powers cartridge-local HV boost (`42.5–50.2 V`) or `12 V` UART transceiver (`<= 18 V` for Milwaukee) |
| **13** | `ADAPT_3V3` | `3.3 V` (`AO3401A` switched) | Switched clean logic rail for cartridge `STM32G031`, `M24C02`, NFC, or ADC |
| **14–15** | `I2C_DOCK_SDA` / `SCL` | `3.3 V` hardware `I2C1` + `SRV05-4` ESD | **Dual-role bus:** runtime CRC-8 telemetry protocol **AND** `100 kHz` ST `AN4221` firmware flashing |
| **16–17** | `ADAPT_NRST` / `ADAPT_BOOT0` | `3.3 V` Base-controlled | Hardware-forced entry into ST factory ROM I²C bootloader (100% unbrickable) |
| **18** | `ADAPT_INT_N` | `3.3 V` open-drain interrupt | Instant cartridge alert (FlexVolt interlock trip, pack inserted, over-temp fault) |

---

## 3. Unbrickable In-Dock Cartridge Flashing (`ST AN4221`)

1. Blank `STM32G031F8P6` cartridge goes straight into the Base underside bay — zero ST-Link, SWD header, or pogo jig required.
2. Base enables `ADAPT_3V3`, reads the cartridge's **`M24C02` ID EEPROM (`I2C 0x50`)** to identify the brand (`makita_lxt`, `dewalt_20v_60v`, `milwaukee_m18`, `hikoki_multivolt`, `dyson_v6_v15`, or future `hilti_nuron`).
3. If the cartridge is blank or outdated, Base asserts **`ADAPT_BOOT0 = HIGH`**, pulses **`ADAPT_NRST = LOW → HIGH`**, and streams the verified brand image from its `16 MB` flash vault (or Wi-Fi Web-UI) to ST's permanent factory ROM I²C bootloader at **`0x56`** in `< 1.5 s` (`firmware/include/cellbridge/SmartAdapterProtocol.hpp`).
4. Base releases `ADAPT_BOOT0 = LOW`, resets `ADAPT_NRST`, and validates the cartridge's CRC-8 capability banner before enabling any pack operation.

---

## 4. Brand-Encapsulated Cartridge Hardware (First Revision + Future)

Every OEM terminal block is mechanically clamped inside a **2-piece bolted shell** (`4× M3` bolts into heat-set inserts) with `4 mm` solid backstops and a clamp plate, `14 AWG` silicone pigtails to `P1/P2`, tied to the clamp plate, and soldered 24 AWG signal wires (`J2`):

- **Makita 18V LXT:** Full 6-pin `DC18RC` charger block (`643832-8`: `B+`, Star, 1-Wire DATA, TH, `CHG_EN`, `B−`) + local `5 V / 470 Ω` strong pull-up stage.
- **Milwaukee M18:** 5-pin block (`4931465347`) + local **`TJA1021T`** J2 UART transceiver (`Pin 8` NC per NXP datasheet) keeping idle `J2 < 1 V` to avoid dumb-charge logs.
- **HiKOKI / Hitachi MultiVolt (18/36V):** 5-pin block (`339383`) + local **`LM51581`** (`85 V` switch, 60 V input) **`42.5 V`** `C+` wake boost through `R18 (1.5 kΩ 2512 2 W)` + `D4 (US1M)` (<=28 mA logic-level wake, not the charge path) (`60 µF` nominal at `VIN`, `33 µF/63 V` + `4.7 µF` at `HV_WAKE_OUT`; refused below `10 V` input) + `LD` UART + `T` thermistor. `HIK_LD_DATA` is protected by `1 kΩ` series `R5` + `BZT52C4V3` zener (`C2113`) on the MCU side; on the Makita cartridge `MAK_1W`, `MAK_STAR` and `MAK_CHG_EN` each get `4.7 kΩ` + `BZT52C4V3` (`R4`/`DZ1`, `R6`/`DZ2`, `R7`/`DZ3`) and `MAK_TH` gets `4.7 kΩ` + `BAT54S` (`R8`/`D3`), since the strong `470 Ω` line-side pull-up can back-drive an unpowered `STM32G031` past its `4.0 V` non-FT abs-max.
- **DeWalt 20V MAX / 60V FlexVolt:** 8-pin block (`N438683`) + mechanical FlexVolt slide-switch boss & **`D2F-01F` interlock switch on `J3`** + local `C1–C4` 5S sensing/bleed (`<= 50 mA`) + local **`LM51581`** **`50.2 V`** wake boost routed safely to `PACK_POS` via `R17 (1.5 kΩ 2512 2 W, C175461)` + `D3 (US1M 1000 V)` — `BST_EN` is gated in firmware on the `SW1` FlexVolt interlock (wake current `<= 70 mA` at 70 V), and boost is refused below `10 V` input (`kMinBoostInputMv` contract). `LM51581` `VIN` carries a low-profile MLCC bank `6× 10 µF/50 V 1206 (C13585, JLC Basic)` + `1 µF/50 V` ceramic; `HV_WAKE_OUT` carries `7–8× 4.7 µF/100 V 1206 (C237304) + C4` (`>= 32.9 µF` nominal; **DC-bias derating:** no manufacturer bias curves were published for `GRM31C..475K`/`CL31A..106K` in the sourced package, so **15% residual capacitance is conservatively assumed** at `24 V VIN` and `42.5/50.2 V VOUT` → effective `~9 µF` input bank, `~5.6 µF` output bank). At the actual wake load (`1 kΩ`, `~50 mA`) the 400 kHz boost ripple is `I·D/(f·C_eff) ≈ 0.05·0.52/(400k·5.6µF) ≈ 12 mV` — negligible; `SW` overshoot and load-release are bounded by the fitted `R7/R20 100 Ω + C19 1.5 nF` RC snubber (ngspice: `vsw<58 V`, `vout_rel<60 V`, `vout_ss≈50.2 V` at `VIN=10/24 V`). `50.2 V` is retained because it is the minimum FlexVolt wake threshold; margin to the `60 V` abs-max is `9.8 V (16.4%)`. — SMD electrolytics were ruled out because the carrier bay leaves only `~2.65 mm` free height under the adapter B.Cu (1206 max `1.8 mm` → `0.85 mm` clearance).
- **Dyson V7/V8:** Centered 4-blade bayonet shoe (`967834-02`) + `J3` 6S internal probe header. Each tap `DYS_C1..C5` (up to ~21 V) is divided `200 kΩ/27 kΩ` + `10 nF` at the `STM32G031` ADC pin → `21 V × 27/227 ≈ 2.50 V` full-scale; adapter firmware must scale `cell_mv = adc_mv × 227/27`. `DYS_DATA` is protected by `1 kΩ` series `R15` + `BZT52C4V3` zener (`C2113`) on the MCU side (line-side pull-up + `SMF24A` TVS retained).
- **Future Plug-In Cartridges (Zero Base Redesign):** **Hilti Nuron B22** (`STM32G0B1` FDCAN + `TJA1462` + I²C NFC frontend — strictly read-only), **Bosch 18V**, **Makita XGT 40V**, **EGO 56V**, **Festool BP 18**, **Metabo CAS**, **Parkside**, and **Universal Internal Balance Clip**.

---

## 5. Workshop Ingress & Safety Hardening (Target `IP54`)

- **Base Enclosure (`105 × 66 × 30 mm`):** TPU cover for the empty dock (`accessories/cellbridge_dock_blank_plug.step`), three guide posts and three stops that keep a reversed adapter off the pins, two latches with squeeze buttons on the long sides that hold the adapter, `0.75 mm` Z-overlap clamshell tongue-and-groove, flush `1.20 mm` LCD recess (`52.2 × 40.0 × 0.75 mm` clear PC lens + `0.45 mm` 3M VHB closed-cell foam gasket), tightened USB-C/DC bores with tethered silicone bungs, and **mandatory EVT acrylic conformal coat** (masked off contacts/buttons/shunt).
