# Hilti B 22 before Nuron: what an owner may repair, and what CellBridge will do

*Research of 2027-01-02. An engineering brief, not legal advice. We have measured no Hilti pack: everything below comes from forum posts, videos and shop pages, listed in [Hilti sources](hilti-sources.md). Treat each technical statement as a report by one or a few people.*

This page is about the 21.6 V "B 22" packs of the CPC series (for example B 22/2.6, B 22/4.0, B 22/5.2, B 22/8.0), sold before the Nuron platform. For Nuron see [Hilti Nuron: owner repair](hilti-nuron-owner-repair.md). No Hilti adapter is planned.

## Short answer

- These packs have no radio, no NFC tag and no link to Hilti. We found no report of a theft, fleet or exchange lock on them, so `LEG-3` does not arise.
- What stops a pack is a protection latch after a deep or uneven discharge. That is the case [`LEG-7`](legal-risk-register.md) allows, if the cells pass the health gate.
- Repair is established practice: shops replace the cells and keep the original board, and copied boards and shells are on sale.
- Nothing is measured. The data contact, and why packs made after about 2020 stay latched, are unpublished.

## 1. What is reported

| Pack | Report | Source |
| --- | --- | --- |
| 2017, 5.2 Ah | After two cells were replaced the charger stops after three seconds. Cells were between 3.5 and 3.89 V. Advice given: make all cells equal, re-seat the board; "older" packs kept no memory of the fault. | [werkzeug-news.de](https://www.werkzeug-news.de/threads/hilti-akku-reparieren-elektronik-problem.46297/) |
| B 22/4.0 and 5.2, age unknown | One LED blinks green, no tool runs. Cells at 2.4 to 3.2 V, board fully potted. | [Badcaps](https://www.badcaps.net/forum/troubleshooting-hardware-devices-and-electronics-theory/troubleshooting-game-consoles-other-weird-devices/3283220-hilti-battery-b22-4-0-blink-green-but-not-responding) |
| B 22/4.0 | After balancing the cells and cleaning the pressed-on contacts between board and cells, the pack came back when `+` was briefly bridged to the contact next to it. Commenters confirm this, and also that the original charger alone brought their packs back. | same thread, and a [video](https://www.youtube.com/watch?v=TVYLEUM5D6w) (Russian) |
| After about 2020 | Reported not to come back by themselves. No cause published. | [laptopu.ro](https://www.laptopu.ro/community/power-tools-battery-pinout/hilti/) (search excerpt only) |
| 2023, 8 Ah | Cells down to 0.3 V. With new cells an extra small board with a fuse gave 4 V at the output; the pack worked after that board was removed. | [Endless-Sphere](https://endless-sphere.com/sphere/threads/hilti-battery-repair-new-bms-and-stepdown.126342/) |

Common causes named in these reports: one or two dead cells, cells out of balance, and corroded pressed-on sense contacts.

**Contacts.** One [opened pack](https://toolcroze.com/hilti-b22-battery-pinout-wiring-diagram/) shows five contacts. Its author names them temperature, `−`, data, `+` and sense, and found five cell taps on the board inside. Only the power contacts are certain. Nobody has published what the data contact carries or whether a tool needs it.

**Home methods we do not copy.** Published "resets" charge a flat pack from another battery or a supply for 15 seconds, or bridge contacts by hand. None checks the cells first. A cell that sat below about 2 V can be damaged, and forcing charge into it is a fire risk.

## 2. The law

The points of the [Nuron page](hilti-nuron-owner-repair.md#3-law-that-helps-an-owner-and-how-far-it-goes) apply, with two differences:

- There is no lock held for somebody else and no connected service, so the Data Act gives nothing here and the theft question does not come up.
- Nothing is known to be protected by a key. If a capture shows authentication, or the only way is reading out the chip, work stops (`LEG-1`, `LEG-2`).

Replacing cells is repair of the owner's property. Two limits stay: a rebuilt pack is no longer the product Hilti tested, so whoever rebuilds and sells it carries the product-safety duty; and the name Hilti may be used only to say what a part fits (`LEG-6`).

## 3. What CellBridge will do with a B 22 pack

| Situation | Action | Rule |
| --- | --- | --- |
| Any pack | Show voltage, temperature and resistance under the load pulse | none needed |
| Latched, every cell at or above 2.50 V, spread within limits, 5 to 45 °C | Wake through the 85 mA pre-charge path, at most 10 s | `LEG-4`, `LEG-7` |
| Any cell below 2.50 V, or pack shorted | Refused. Cells must be replaced first | `LEG-4` |
| Worn cells | Shown as worn | `LEG-5` |
| A reset that needs a key or a chip readout | Not done | `LEG-1`, `LEG-2` |

Cell voltages are reachable only if the taps can be contacted from outside. Without them the health gate has the pack voltage alone, which is not enough for a blind wake of a pack that was deeply discharged.

## 4. What must be measured first

Use packs and a charger you own; one working pack and one that refuses charge, if possible.

1. Voltage of every contact against `B−`, then its resistance to `B−`, pack out of the tool. Photo with the values written on it.
2. The same with the pack in the charger, through a pass-through with a 100 mA fuse and 10 kΩ in each tap wire.
3. Record the data contact with a logic analyser during insertion and charging, on both packs. The difference is the finding.
4. Note the year of manufacture and whether an extra small board sits at the output.

Nothing transmits in these steps.
