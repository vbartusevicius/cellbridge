<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme-banner-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/readme-banner-light.svg">
    <img alt="CellBridge — one tester for cordless tool batteries, with one small adapter per brand" src="docs/assets/readme-banner-light.svg" width="840">
  </picture>
</p>

<p align="center">
  <strong>One tester for the cordless tool batteries of several brands: change the small adapter, keep the base.</strong>
</p>

<p align="center">
  <a href="https://github.com/vbartusevicius/cellbridge/actions/workflows/ci.yml"><img src="https://github.com/vbartusevicius/cellbridge/actions/workflows/ci.yml/badge.svg" alt="CI status"></a>
  <img src="https://img.shields.io/badge/Stage-Prototype%20(0%20Built)-d97706" alt="Stage: prototype, none built">
  <img src="https://img.shields.io/badge/Adapters-5%20Brand%20Boards-2ea043" alt="Five brand adapter boards">
  <a href="LICENSE.md"><img src="https://img.shields.io/badge/License-CERN--OHL--S%20%2F%20GPL--3.0-0969da" alt="License"></a>
</p>

<p align="center">
  <a href="#supported-batteries">Batteries</a> ·
  <a href="#try-it-in-60-seconds">Try It</a> ·
  <a href="#how-it-works">How It Works</a> ·
  <a href="#safety">Safety</a> ·
  <a href="#hardware">Hardware</a> ·
  <a href="#build-one">Build One</a> ·
  <a href="#development">Development</a>
</p>

<p align="center">
  <img src="docs/assets/hero.png" alt="Exploded and assembled view: base, brand adapter and battery pack" width="640">
</p>

> [!IMPORTANT]
> **This is a prototype design. No unit has been built yet**, and nothing has been measured on a real battery. The firmware shows the pack's voltage. It can also read the data of Makita LXT and XGT, Milwaukee M18 and HiKOKI packs, tested only against simulated packs so far. It can level the cells of a DeWalt pack, also only tried against simulated packs. It refuses the load, wake and reset functions.

---

## Supported Batteries

What the hardware of each adapter is made for:

| Battery | Voltage | Cell voltages | Temperature | Charge count, faults | Level the cells | Clear a lockout |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **Makita LXT** | 18 V | over data link | over data link | over data link | – | some packs ¹ |
| **Makita XGT** | 36–40 V | over data link | over data link | over data link | – | no ² |
| **Milwaukee M18** | 18 V | over data link | over data link | over data link | – | – |
| **HiKOKI / Hitachi MultiVolt, BSL** | 18 / 36 V | over data link ³ | over data link | over data link | – | some packs ⁴ |
| **DeWalt 20V MAX / XR** | 20 V | **direct contacts** ⁶ | sensor contact ⁶ | the pack has no data | **yes** ⁶ | not needed |
| **DeWalt FlexVolt** | read as 20 V ⁵ | **direct contacts** ⁶ | sensor contact ⁶ | the pack has no data | **yes** ⁶ | not needed |

¹ Packs with an HC908 or STM32 chip. Packs with a Renesas F0513 chip or a blown fuse can only be read.<br>
² The published reset also erases the pack's history and can ruin it, so it is left out.<br>
³ At 36 V only five of the ten cells one by one; the other five as one voltage. Press the pack's charge-level button before reading. Older packs that use another protocol are not read.<br>
⁴ [Another project](https://github.com/TheRepairforge/PocketOBI-BSL) has cleared lockouts on about ten packs. Not written for CellBridge yet.<br>
⁵ A FlexVolt pack gives 60 V only inside a 60 V tool.<br>
⁶ These contacts sit in pairs, one above the other. The case reaches the upper ones from above and the lower ones from the front. Their heights come from photos, so [check them on your pack](docs/pack-measurements.md#dewalt-contacts-at-two-heights) first.

<details>
<summary><strong>How far each adapter is</strong></summary>

<br>

| Battery | Adapter board | Case of the adapter | Data link in the firmware |
| :--- | :--- | :--- | :--- |
| **Makita LXT** | ready to order | print the fit piece first | reading is written, not tested on a pack; no reset |
| **Makita XGT** | ready for prototypes | print the fit piece first; two contacts are placed from a photo | reading is written, not tested on a pack |
| **Milwaukee M18** | ready for prototypes | print the fit piece first | reading is written, not tested on a pack |
| **HiKOKI** | ready for prototypes | print the fit piece first | reading is written, not tested on a pack; measure the contacts before soldering the wires |
| **DeWalt 20V and FlexVolt** | ready for prototypes | print the fit piece first; the small contacts are placed from photos ⁶ | not needed; reading the cells is written, not tested on a pack |

</details>

**Not supported:**

| Battery | Why |
| :--- | :--- |
| Bosch 18V | its contacts give only pack voltage, temperature and two coding resistors |
| Dyson | no useful data: no cell voltages on any model |
| Hilti | nobody has published how its packs talk; CellBridge will never lift a theft, fleet or exchange lock ([what an owner may repair](docs/compliance/hilti-nuron-owner-repair.md)) |
| EGO 56V, Festool, Metabo, Parkside, Ryobi | no adapter yet; the base is made for up to 70 V |

The contacts, sources and reasons are in the [architecture document](docs/architecture/system-architecture.md#4-brand-encapsulated-cartridge-hardware-first-revision--future).

---

## Try It in 60 Seconds

No hardware needed. This gives the companion software a made-up Makita pack with one nearly empty cell and prints its verdict:

```bash
docker compose run --rm -T -e PYTHONPATH=software eda python3 - <<'PY'
from cellbridge.workbench import PackSnapshot, evaluate_pack, load_vendor_packs

pack = PackSnapshot("makita_lxt_18v", "demo", (3850, 3840, 3860, 3850, 1850), temp_c=23, pack_ir_mohm=110, cycles=28)
report = evaluate_pack(load_vendor_packs()[pack.vendor_id], pack)
print(report.verdict.value, "-", report.headline)
print(report.recommended_action)
PY
```

```text
RED - CELL <2.5V COPPER-DENDRITE HAZARD
HARD BLOCK: Do not charge or reset cells below 2.5V (fire hazard).
```

Change the five cell voltages (in mV) and run it again. The first run downloads the Docker image, which takes longer.

---

## What It Is For

- **See why a pack is refused:** cell voltages, temperature, charge count and fault data, as far as the brand's pack gives them.
- **Compare packs:** a short load pulse shows how far the voltage drops. This finds clearly weak packs; it is not a laboratory measurement.
- **Wake a pack that is too empty for its charger**, with at most 85 mA and only while its cells are safe.
- **Level the cells** of packs that have contacts for it (DeWalt).
- **Work without a phone or computer:** display, three buttons and three lights. A Wi-Fi page and USB-C are there too.

---

## How It Works

```mermaid
flowchart LR
  PACK["Battery pack"] -->|"rails and<br/>flat contacts"| ADAPTER["Brand adapter<br/>own small chip, knows<br/>this brand's contacts"]
  ADAPTER -->|"18-pin dock"| BASE["Base<br/>measures, checks safety,<br/>stores backups"]
  BASE --> UI["Display, buttons, lights<br/>Wi-Fi page, USB-C"]
```

1. **Stack it:** slide the adapter onto the pack and put the base on top. It fits one way round only, and two latches hold it.
2. **The base knows the brand:** it reads which adapter is under it. A new adapter gets its firmware from the base, no programmer needed.
3. **Measure, then decide:** the base measures the pack and shows the result. Anything that sends current into or out of the pack must be confirmed on the device itself or over USB, also when it was asked for over Wi-Fi.

---

## Safety

Lithium packs burn when they are treated badly. These limits are part of the design:

- **No action without data:** if a cell voltage or the temperature is unknown, the base refuses.
- **No action on a damaged pack:** it refuses below 2.50 V per cell, with a shorted cell group, or outside 5–45 °C.
- **The load pulse ends by itself** after about 5 ms. A separate timer circuit does this, so a crashed processor cannot keep it on.
- **Backup first:** a pack's memory is saved before anything is written to it.

What CellBridge will not do is written down too: [legal limits](docs/compliance/legal-risk-register.md).

---

## Hardware

| Base Board — Top | Base Board — Bottom |
| :---: | :---: |
| ![Base board, top](docs/images/cellbridge_base-top.png) | ![Base board, bottom](docs/images/cellbridge_base-bottom.png) |

- **Base (`54 × 86 mm`, 4 layers):** ESP32-S3 with Wi-Fi, 2.4″ display, three buttons, three lights. It runs from USB-C or a 12–24 V supply.
- **Pack side:** made for up to 70 V and fused at 2 A.
- **Adapters (2 layers):** each has its own small STM32G031 chip and an 18-pin dock socket.
- **Case:** a tray with two spring latches, a lid and a soft bumper. Two side buttons release the adapter.

<details>
<summary><strong>The five adapter boards</strong></summary>

<br>

| Adapter | Top | Bottom |
| :--- | :---: | :---: |
| **Makita LXT** | ![Makita LXT adapter, top](docs/images/adapter_makita_lxt-top.png) | ![Makita LXT adapter, bottom](docs/images/adapter_makita_lxt-bottom.png) |
| **Makita XGT** | ![Makita XGT adapter, top](docs/images/adapter_makita_xgt-top.png) | ![Makita XGT adapter, bottom](docs/images/adapter_makita_xgt-bottom.png) |
| **Milwaukee M18** | ![Milwaukee M18 adapter, top](docs/images/adapter_milwaukee_m18-top.png) | ![Milwaukee M18 adapter, bottom](docs/images/adapter_milwaukee_m18-bottom.png) |
| **HiKOKI** | ![HiKOKI adapter, top](docs/images/adapter_hikoki_multivolt-top.png) | ![HiKOKI adapter, bottom](docs/images/adapter_hikoki_multivolt-bottom.png) |
| **DeWalt** | ![DeWalt adapter, top](docs/images/adapter_dewalt_20v_60v-top.png) | ![DeWalt adapter, bottom](docs/images/adapter_dewalt_20v_60v-bottom.png) |

</details>

<details>
<summary><strong>The case of the base and the adapters</strong></summary>

<br>

![Exploded view with the name of every part](docs/assets/cellbridge_stack_assembly.png)

![Case of the base: lid, underside, bumper and assembled](docs/assets/cellbridge_enclosure_sheet.png)

![The five adapters from the battery side, and their dock side](docs/assets/cellbridge_adapters_sheet.png)

</details>

---

## Build One

1. **Order the boards.** Every folder in [`hardware/releases/evt-reva`](hardware/releases/evt-reva) holds the Gerbers, the parts list and the placement file for JLCPCB. For the base, choose **ENIG** finish, **1 oz inner copper**, **0.25 mm vias** and **Standard** assembly on both sides. With Economic assembly JLCPCB leaves out the relay `K1`.
2. **Order the other parts:** [`order_elsewhere.csv`](hardware/releases/evt-reva/order_elsewhere.csv) has the flat contacts, display, sockets and screws.
3. **Print the case** from [`enclosure`](hardware/releases/evt-reva/enclosure). The tray needs nylon powder printing (MJF or SLS) because of its latches. For an adapter, print its [fit piece](docs/pack-measurements.md) first and try it on your pack: the sizes come from other people's adapters.
4. **Follow [Assembly and first power-up](docs/assembly.md)** step by step. The first tests run without a battery.

> [!WARNING]
> The contacts of a pack carry its full voltage. A tool across them is a short circuit that burns and sprays metal.

---

## Development

Everything runs in Docker. Nothing else has to be installed.

<details>
<summary><strong>Commands for circuits, case, firmware and software</strong></summary>

```bash
# Circuits, order files and board tests
docker compose run --rm -T -e JLC_LIVE=0 eda "board circuits && board release && python3 -m pytest hardware/tests -q"
# Case
docker compose run --rm -T cad "python3 -m pytest mechanical/tests -q"
# Firmware: tests on the computer, adapter images, base image
docker compose run --rm -T fw "bash scripts/fw_build.sh"
# Companion software and style
docker compose run --rm -T eda "python3 -m pytest software/tests -q"
docker compose run --rm lint check .
```

</details>

| Folder | Contents |
| :--- | :--- |
| [`hardware/`](hardware/) | circuits, layouts, simulations and order files of the base and five adapters |
| [`mechanical/`](mechanical/) | the case as parametric CAD, with fit tests |
| [`firmware/`](firmware/) | base (ESP32-S3) and adapters (STM32G031); [commands and open points](firmware/README.md) |
| [`software/`](software/) | battery descriptions, simulator and the Wi-Fi page |
| [`docs/`](docs/) | [assembly](docs/assembly.md), [battery packs](docs/pack-measurements.md), [architecture](docs/architecture/system-architecture.md), [market](docs/market/competitive-and-pain-analysis.md), [legal limits](docs/compliance/legal-risk-register.md) |
| [`product/`](product/) | project status, costs and reviews |

---

See [LICENSE.md](LICENSE.md) for the license of each folder and [AGENTS.md](AGENTS.md) for contributor rules. Brand names belong to their owners and only say which batteries an adapter fits.
