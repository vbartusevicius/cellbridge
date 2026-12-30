# CellBridge — Legal, IP, Regulatory & Li-Ion Safety Risk Register

*Engineering-compliance brief (not formal legal advice). Items marked `COUNSEL` require licensed attorney sign-off prior to commercial DVT/PVT sale; items marked `LAB` require accredited test reports.*

## 1. Hard Legal & Safety Red Lines (`LEG-1`..`LEG-6`)

| ID | Rule | Enforcement Layer | Basis |
| --- | --- | --- | --- |
| `LEG-1` | **Zero Cryptographic Authentication / TPM Bypass:** Never circumvent signed challenge-response, extract OEM secret keys, or glitch MCU readout protection (e.g., Ryobi 40V CRP, Hilti Nuron CAN/NFC auth). | Firmware + CI policy | US DMCA §1201(a)(2) anti-trafficking; EU InfoSoc 2001/29/EC Art. 6. |
| `LEG-2` | **Zero OEM Binary Dumps / Golden Images:** Never commit, bundle, or distribute OEM firmware binaries or EEPROM images. Clean-room bus-observed protocols + user's own-pack backup/restore only. | Repo CI check + `SnapshotVault` | Copyright law; EU Computer Programs Directive 2009/24/EC Art. 6. |
| `LEG-3` | **No Hilti Fleet / Stolen-Asset Unlocking:** Never implement or market unlock commands for Hilti Nuron ON!Track Fleet-locked batteries (leased third-party property). | Protocol Registry exclusion | Theft/conversion facilitation + B2B IP enforcement risk. |
| `LEG-4` | **Non-Bypassable Li-Ion Safety Health Gate (Zero Blind PF Wipe / Zero Deep-Discharge Revival):** Refuse pre-charge, balance, or fault reset if any cell `< 2.50 V` (copper-dendrite thermal runaway zone `< 1.5–2.0 V`), shorted cell group, abnormal `dV/dt`, or pack temperature outside `5..45 °C`. No "override anyway" UI button. | Base `ESP32-S3` `SafetyHealthGate` + standalone `TLC555IDR`/`INA228 ALERT` `<= 25 ms` hardware cutoff + cartridge `STM32G031` interlocks | EU Product Liability Directive (EU 2024/2853 — firmware is a strict-liability "product"); GPSR (EU 2023/988); US strict tort liability. |
| `LEG-5` | **Zero Cycle-Count / Date Forgery:** Never offer commands to roll back cycle counters or alter manufacture dates for resale deception. | Firmware & Software API | EU/US consumer fraud statutes. |
| `LEG-6` | **Nominative Fair Use & Unbranded EVT Shells:** Keep EVT enclosures unbranded until EUIPO/USPTO clearance on "CellBridge". Adapter listings use word marks only (*"Compatible with [Brand] — not affiliated"*), zero OEM logos or trade-dress colors (DeWalt yellow/black, Milwaukee red). Run per-brand slide-rail FTO before hard tooling (`COUNSEL`). | Mechanical CAD + Marketing | EU/US trademark, trade dress, and design/utility patent law. |

## 2. Regulatory Tailwinds & Certification Roadmap

- **EU Battery Regulation (EU 2023/1542):** Art. 3(1)(23) explicitly recognizes makers of battery repair/diagnostic tools as **"independent operators."** Keep CellBridge strictly a *diagnostic/service instrument* (do not resell refurbished battery packs directly, which triggers economic-operator battery conformity obligations).
- **EU Right to Repair Directive (EU 2024/1799):** Reinforces independent service legitimacy across Europe.
- **Target CE / FCC Compliance Path (v1 SELV-Powered Base):**
  - Powered externally via certified SELV USB-C (5 V) or 12–24 V DC PSU; battery port rated `0–70 V DC` continuous (`2 A` `250 V` fuse, `SMCJ70CA` `113 V` max clamp, `150 V` HV MOSFETs — below `75 V DC` LVD normal operating boundary, targeting full EN 61010-1 PD2 safety verification `LAB`).
  - **EMC 2014/30/EU:** EN 55032 / EN 55035 (radiated/conducted emissions, ESD, EFT, surge) (`LAB`).
  - **Safety / LVD 2014/35/EU:** EN 61010-1 (measurement/test equipment) + EN 60335-2-29 abnormal-operation & reverse-polarity checks for wake/balance path (`LAB`).
  - **RED 2014/53/EU:** Pre-certified `ESP32-S3-WROOM-1-N16R2` module (FCC ID `2AC7Z-ESPS3WROOM1`, Quad PSRAM) + host RED Art. 3 EMC/safety assessment (`LAB`).
  - **RoHS 2011/65/EU (EN IEC 63000 TCF), WEEE 2012/19/EU, GPSR (EU 2023/988), FCC Part 15B SDoC.**
  - **Product Liability Insurance** (explicitly covering Li-ion fire / consequential property damage) required prior to first commercial shipment (`COUNSEL`).
