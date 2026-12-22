# CellBridge Rev B — Smart-Edge System & 18-Pin Vertical I²C Dock Architecture

## 1. Architectural Partitioning: Single-MCU `0–70 V` Base + Brand-Encapsulated `STM32G031` Cartridges

CellBridge Rev B enforces **100% hardware and firmware brand isolation**:
- **Universal Base Console (`100 × 66 × 27 mm`, `86 × 54 mm` 4L PCB, `144` parts, `0805` SMDs):** Owns *only* the universal `0–70 V DC` power path (`125 V` fuse, `SMCJ70CA`, `10 mΩ` Kelvin `INA226`), `2.0 A` hardware-guarded `<= 25 ms` pulse-IR load (`TLC555IDR` + `Q13` + `150 V` `SUD15N15`), `<= 0.73 A` `K1` safe-wake pre-charge, `2.4"` IPS LCD + 1-pin `ADC1` 3-button ladder + hidden RGB LEDs + sealed buzzer, `16 MB` `W25Q128` Snapshot Vault, `ESP32-S3-WROOM-1-N16R2` Wi-Fi/USB-C Web-UI, and the universal **`18P` (`2×9`) vertical blind-mate I²C dock**. It knows **nothing** about DeWalt `C1–C4`, Makita 1-Wire timing, Milwaukee `12 V` J2, or HiKOKI `42 V` boost.
- **Swappable Brand Adapter Cartridge (`58 × 38 mm` 2L PCB inside 2-piece bolted shell):** Each brand cartridge runs its own **`STM32G031F8P6` (`C529334`) + `M24C02` (`C7562`)** acting as a standardized CRC-8 I²C slave to the Base and encapsulates 100% of that brand's OEM terminal block, voltage boost, protocol transceiver, cell-tap balancing, and mechanical interlocks.

```mermaid
flowchart TB
  PWR["Dual SELV Power<br/>USB-C 5V + DC Jack 12-24V 5A<br/>(AO4421 -60V Ideal-OR)"] --> REG["Power Tree<br/>TPS54360B 5.035V · SY8089 3.33V"]
  MCU["ESP32-S3-WROOM-1-N16R2 (Quad PSRAM)<br/>SafetyHealthGate · Wi-Fi / USB-C WebUI<br/>16MB W25Q128 Snapshot Vault"] --> UI["2.4in SPI IPS LCD (GMT024-08)<br/>1-Pin ADC1 3-Button Ladder<br/>3x Hidden SK6805 LEDs · Sealed Buzzer"]
  MCU --> GUARD["Hardware Safety Guard<br/>TLC555IDR + Q13 5V Trigger (24.2 ms Hard Cap)<br/>INA226 ALERT_N -> Pin 4 RESET"]
  GUARD --> LOAD["0-70V Power Front-End<br/>125V 15A Fuse · SMCJ70CA (113V Clamp)<br/>SUD15N15 150V 2.0A Pulse-IR · K1 <=0.73A Wake<br/>10 mOhm Kelvin Shunt + INA226 (I2C0)"]
  MCU --> DOCK["Keyed 18P (2x9) Vertical Blind-Mate I2C Dock (J1, C22373914)<br/>PACK+/- + Dual 70V NC Guards + Switched VBUS/3V3<br/>I2C_DOCK + NRST + BOOT0 + INT_N"]
  LOAD --> DOCK
  DOCK --> CART["Swappable Brand Cartridge (STM32G031F8P6 + M24C02)<br/>100% Brand-Local OEM Block, Boost, Transceivers, Interlocks & Balance<br/>Unbrickable <1.5s In-Dock Flashing via ST AN4221 (I2C 0x56)"]
```

---

## 2. Universal `18P` (`2×9`) Vertical Blind-Mate I²C Dock Pinout (`J1`, `C22373914`)

Base PCB `J1` (`B.Cu`) mates straight down (`-Z`) onto Adapter PCB `J1` (`F.Cu`) with `< 0.05 mm` 1:1 pin-for-pin alignment:

| Pins | Net | Voltage / Rating | Role |
|---|---|---|---|
| **1–3** | `PACK_POS_RAW` | `0–70 V DC` continuous (`125 V` `15 A` fused) | Main `B+` (`3×` parallel pins) → Base `F1`, `SMCJ70CA`, `2.0 A` pulse-IR & `K1` safe-wake |
| **4–5** | **NC Guard #1** | High-voltage creepage barrier | Unconnected `PACK+ ↔ PACK−` isolation pins |
| **6–8** | `PACK_NEG` | `0–0.2 V` Kelvin return | Main `B−` (`3×` parallel pins) → Base `10 mΩ` `INA226` low-side Kelvin shunt |
| **9–10** | **NC Guard #2** | `EN 61010-1` HV ↔ SELV barrier | Unconnected isolation barrier between battery power and logic bay |
| **11** | `SGND` | `0 V` | Clean logic & analog ground reference |
| **12** | `ADAPT_VBUS` | `5 V` or `12–24 V` (`1.5 A` PPTC, `AO4421` switched) | Powers cartridge-local HV boost (`42.5–50.2 V`) or `12 V` UART transceiver (`<= 18 V` for Milwaukee) |
| **13** | `ADAPT_3V3` | `3.3 V` (`AO3401A` switched) | Switched clean logic rail for cartridge `STM32G031`, `M24C02`, NFC, or ADC |
| **14–15** | `I2C_DOCK_SDA` / `SCL` | `3.3 V` hardware `I2C1` + `SRV05-4` ESD | **Dual-role bus:** runtime CRC-8 telemetry protocol **AND** `400 kHz` ST `AN4221` firmware flashing |
| **16–17** | `ADAPT_NRST` / `ADAPT_BOOT0` | `3.3 V` Base-controlled | Hardware-forced entry into ST factory ROM I²C bootloader (100% unbrickable) |
| **18** | `ADAPT_INT_N` | `3.3 V` open-drain interrupt | Instant cartridge alert (FlexVolt interlock trip, pack inserted, over-temp fault) |

---

## 3. Unbrickable In-Dock Cartridge Flashing (`ST AN4221`)

1. Blank `STM32G031F8P6` cartridge snaps straight into the Base underside bay — zero ST-Link, SWD header, or pogo jig required.
2. Base enables `ADAPT_3V3`, reads the cartridge's **`M24C02` ID EEPROM (`I2C 0x50`)** to identify the brand (`makita_lxt`, `dewalt_20v_60v`, `milwaukee_m18`, `hikoki_multivolt`, `dyson_v6_v15`, or future `hilti_nuron`).
3. If the cartridge is blank or outdated, Base asserts **`ADAPT_BOOT0 = HIGH`**, pulses **`ADAPT_NRST = LOW → HIGH`**, and streams the verified brand image from its `16 MB` `W25Q128` Vault (or Wi-Fi Web-UI) to ST's permanent factory ROM I²C bootloader at **`0x56`** in `< 1.5 s` (`firmware/include/cellbridge/SmartAdapterProtocol.hpp`).
4. Base releases `ADAPT_BOOT0 = LOW`, resets `ADAPT_NRST`, and validates the cartridge's CRC-8 capability banner before enabling any pack operation.

---

## 4. Brand-Encapsulated Cartridge Hardware (First Revision + Future)

Every OEM terminal block is mechanically clamped inside a **2-piece bolted shell** (`4× M3` bolts into heat-set inserts) with `4 mm` solid backstops, a **2-bend Z-labyrinth wire tunnel**, `14 AWG` silicone pigtails to strain-relieved `P1/P2` cups, and a keyed `JST-XH` (`J2`) signal harness:

- **Makita 18V LXT:** Full 6-pin `DC18RC` charger block (`643832-8`: `B+`, Star, 1-Wire DATA, TH, `CHG_EN`, `B−`) + local `5 V / 470 Ω` strong pull-up stage.
- **Milwaukee M18:** 5-pin block (`4931465347`) + local **`TJA1027T`** `12 V` J2 UART transceiver (`Pin 8` NC per NXP datasheet; keep `ADAPT_VBUS <= 18 V`) keeping idle `J2 < 1 V` to avoid dumb-charge logs.
- **HiKOKI / Hitachi MultiVolt (18/36V):** 5-pin block (`339383`) + local **`XL6019E1`** **`42.5 V`** `C+` wake boost + `LD` UART + `T` thermistor.
- **DeWalt 20V MAX / 60V FlexVolt:** 8-pin block (`N438683`) + mechanical FlexVolt slide-switch boss & **`SW1` interlock** + local `C1–C4` 5S sensing/bleed (`<= 50 mA`) + local **`XL6019E1`** **`50.2 V`** wake boost routed safely to `PACK_POS` via `R17 (100 Ω 1206)` + `D3 (US1M 1000 V)`.
- **Dyson V7/V8:** Centered 4-blade bayonet shoe (`967834-02`) + `J3` 6S internal probe header.
- **Future Plug-In Cartridges (Zero Base Redesign):** **Hilti Nuron B22** (`STM32G0B1` FDCAN + `TJA1462` + I²C NFC frontend — strictly read-only), **Bosch 18V**, **Makita XGT 40V**, **EGO 56V**, **Festool BP 18**, **Metabo CAS**, **Parkside**, and **Universal Internal Balance Clip**.

---

## 5. Workshop Ingress & Safety Hardening (Target `IP54`)

- **Base Enclosure (`100 × 66 × 27 mm`):** Captive snap-fit `18P` undocked blanking plug (`accessories/cellbridge_dock_blank_plug.step`), closed `0.80 mm` latch-pocket bottom floor, `0.75 mm` Z-overlap clamshell tongue-and-groove, flush `1.20 mm` LCD recess (`52.2 × 40.0 × 0.75 mm` clear PC lens + `0.45 mm` 3M VHB closed-cell foam gasket), `0.30 mm` TPU button-slot & bumper-release membranes, tightened USB-C/DC bores with tethered silicone bungs, and **mandatory EVT acrylic conformal coat** (masked off contacts/buttons/shunt).
