# Hilti Nuron: what an owner may repair, and what CellBridge will do

*Research of 2027-01-02. An engineering brief, not legal advice. We have measured no Hilti pack: everything below comes from the sources listed at the end. Each claim says whether its source was read directly or only as a search-result excerpt.*

No Hilti adapter is planned. This page records what is known, so that the rule in [`LEG-7`](legal-risk-register.md) can be applied to a Nuron pack once somebody has measured one.

## Short answer

- A Nuron pack can be locked for different reasons. Only one is documented by Hilti: the lock after an exchange, when the owner already has a replacement pack. Hilti's own flowchart shows that the customer agrees to this lock in return for keeping the old pack. CellBridge never lifts that one (`LEG-3`).
- Only a charger with Hilti's data module (CDM) can deliver that lock. The module is supplied to Fleet and ON!Track customers. A pack charged only on a plain charger is not known to receive any lock command.
- A permanent lock caused by hard use of a healthy pack is not documented anywhere we found. Hilti's manuals describe overload and heat as a temporary state. One forum report shows packs that blink red with good but unbalanced cells; nobody has published the cause.
- If a capture shows a fault latch that a plain command clears, CellBridge may send it under `LEG-7`. If it needs a key, a signed reply or the debug port, CellBridge does not (`LEG-1`).
- The strongest lawful lever an owner has today is the EU Data Act: the owner may ask Hilti for the data the pack produced, which includes error codes and battery status.

## 1. How a Nuron pack locks

| Lock or state | What the source says | Source | Repair case |
| --- | --- | --- | --- |
| Exchange lock | After an end-of-life pack is exchanged for a replacement, the old pack "will automatically lock over time". A connected Nuron charger sends "a lock command, typically after 10 additional charging cycles". A red flashing LED confirms it. | Hilti help centre, [Battery Locking](https://help.ontrack3.hilti.com/hc/en-us/articles/34399880629649-Why-does-Hilti-lock-the-batteries-Battery-Locking) (read in a browser on 2027-01-02). The page adds: "Once locked, the battery cannot be charged further." | None after a free exchange: the replacement is what the owner got for it. Open after a paid replacement, see below. |
| "Locked" in the manuals | "One (1) LED quick-flashes red. The Li-ion battery is locked and cannot be used. Consult Hilti Service." The manuals give no reason. | Hilti operating instructions, for example [this one](https://www.hilti.co.uk/content/hilti/E1/GB/en/op-man.html/2265886/en) (search excerpt) | Unknown until the reason can be read from the pack. |
| Lock command in a patent | A tool or charger stores the identity of a pack and sends it "a lock command" when it is coupled again. Claim 14 has the pack "receiving ... a lock command from a remote computing device", claim 15 names a cloud device, claim 5 adds a self-discharge command. No unlock is described. No authentication or encryption is described. | [EP 3 996 233 A1](https://data.epo.org/publication-server/rest/v1.2/patents/EP3996233NWA1/document.html), Hilti AG, filed 2020-11-09, published 2022-05-11 (read directly) | None: this is the theft and exchange mechanism. A patent shows a design, not what is shipped. |
| End of life | Holding the release button for more than three seconds runs a state-of-health check. One result: the pack "has reached the end of its useful life and has to be replaced". | Hilti TE 2-22 manual, section 3.4.2 (read directly from a [manual mirror](https://www.manualslib.de/manual/898856/Hilti-Nuron-Te-2-22.html?page=37)) | Cells are worn. Replacing cells is repair; forging the health value is not (`LEG-5`). |
| Overload, too hot, too cold | A yellow LED; the manuals say to let the pack reach working temperature and reduce the load. | Hilti manuals (search excerpt) | No repair needed: the state ends by itself. |
| Permanent lock after hard use | Not documented. | None found | Open. See the field report below. |

The same manual section says: "The system does not detect a potential malfunction of the battery due to misuse, for example battery dropped or pierced, external heat damage, etc." So a pack that reports itself healthy may still be damaged, and a pack that is locked is not proven healthy. This is why `LEG-7` keeps the health gate.

**What the exchange costs and what happens to the old pack** (Hilti help centre, read in a browser on 2027-01-02):

- A Fleet pack is exchanged free of charge. It belongs to Hilti.
- A purchased pack inside the "No Cost" period is exchanged free of charge.
- After that period Hilti "will offer you a new Nuron battery at your conditions and based on your needs": the owner buys one.
- Returning the old pack is optional: Hilti "encourages" it, by pickup, at a Hilti Store or at a recycling centre ([return requirements](https://help.ontrack3.hilti.com/hc/en-us/articles/34399870401297), [cost overview](https://help.ontrack3.hilti.com/hc/en-us/articles/34399869743249)).

So an owner may lawfully keep a locked old pack.

**The lock is the price of keeping the pack.** The Battery Locking page carries a flowchart of the exchange. Its steps, read from the picture:

- The customer scans the pack with the application over NFC and sees its state of health.
- With a poor state of health, the customer is asked: "Customer willing to lock/disable battery?"
- Yes: a new pack is delivered, or a trade-in is offered outside the no-cost period, and "Collection of old one optional".
- No: the same, but "Collection of old one mandatory".
- A pack already replaced and not locked: "Battery needs to be collected or locked".

So Hilti offers two ways: give the old pack back, or keep it locked. Keeping it unlocked is not offered, whether the new pack was free or paid. An owner who wants to keep using a worn pack can decline the exchange: the lock is described only as following an exchange.

**Who can send the lock.** Hilti's page on the Cordless Data Module (read in a browser) says the module "connects a compatible Nuron charger to Hilti Cloud", is attached to a C 4-22, C 6-22 or C 8-22 charger before delivery, has its own eSIM (LTE, NB-IoT, 2G), and needs "an eligible Hilti Fleet or ON!Track service". Newer chargers may have it built in ("iCDM"). When a pack is inserted, the module "reads battery and tool information stored inside the battery" and uploads it; it can hold the data of 50 packs while offline. A charger without the module has no link to Hilti, so it is not known to be able to lock a pack. The pack therefore stores tool and usage data that the owner's phone does not show: this is the data a Data Act request (section 3) asks for.

**Field report.** In an [EEVblog thread](https://www.eevblog.com/forum/repair/hilti-nuron-battery-b22-red-light-blink-fix/) (read directly, six posts, 2024-02 to 2026-11) one poster had four B 22-255 packs: "3 have blinking red lights and one it's green but the test mode is also red." The cells were "badly unbalanced" but "in very good shape ( 8mOhm!)", about 3500 mAh. The thread does not say what the packs went through before, and nobody found the cause. The packs came from recycling, so an exchange lock is a likely cause for some of them: exchanged packs are what ends up there. A [video](https://www.youtube.com/watch?v=GGPSC8tR2cI) by the same person shows B 22-85 and B 22-255 packs made in 2022 flashing red a year later; no fix is shown, and the comments under it report none.

## 2. The electronics, as far as published

Two posters in that thread opened packs and disagree. They may have had different models or board versions.

| | Poster 1 (2024-02) | Poster 2 (2026-11) |
| --- | --- | --- |
| Microcontroller | STM32F091 | STM32F051, "no CAN controller at all" |
| Cell monitor | BQ76920 in the text; the poster's own photo shows a chip marked BQ76925 | BQ76925; the microcontroller does the protection in software |
| Transceiver | TPT1042VQ (CAN FD) | TPT1042V |
| Link to charger and tool | CAN, no bit rate given | "plain UART at 9600 8N1 with its own little binary framing" through the CAN transceiver; the pack answers only when polled |
| Checksums | not given | reflected CRC-16/CCITT (polynomial 0x8408) in the application; start byte 0x4B, XOR header checksum and CRC16 in the bootloader |
| NFC | ST25DV04KC tag with an antenna at the front | not mentioned |
| Lock | assumes Hilti resets packs in service; not shown | "i could not identify any locking mechanism in the reversed firmware" (2026-05) |

Other facts from the thread:

- The board is "sealed in hard epoxy".
- The debug port destroys the pack: "just entering debug mode it renders the battery useless, as the BMS never runs the app again."
- No captured message, message number or reset command has been published by anyone.
- The second poster is stuck: the pack "is a slave", silent until polled, so the commands are in the charger. They ask for a charger firmware dump. CellBridge does not take that route (`LEG-2`); listening to a charger we own gives the same commands lawfully.

**What Hilti's patents say about the link** (Google Patents, read in a browser; a patent shows what Hilti designed, not what a given pack contains):

| Patent | What it describes |
| --- | --- |
| US 11,437,657 B2, battery wake-up (granted 2022) | Two lines for differential communication, "COM-High" and "COM-Low", with CAN transceivers on both sides: "the communication system can be configured as a CAN data bus". A wake-up circuit in the pack sits on COM-High and wakes the pack's electronics from a deactivation mode when it sees more than 0.9 V there. An idle (recessive) line is at 2.5 V. |
| EP 3 795 302 A1, "Robust communication" (filed 2019) | Half-duplex differential communication between a transceiver in the tool and one in the pack. Dominant state 1.5 to 3 V between the lines, recessive -0.5 to 0.5 V, up to 12 V against pack ground. "The transceivers ... can be designed as CAN transceivers." |
| EP 4 122 648 A1, communication between tool and pack (filed 2021, withdrawn) | The pack sends signals at regular intervals; if they stop or change, the tool switches off, and may tell the pack to switch off. A "synchronization pattern" sets the transmission rate ("baud rate"). |

None of the three describes authentication, a key or a lock. Half-duplex with a synchronisation pattern for the bit rate fits the second poster's serial link through a CAN transceiver better than real CAN frames.

**Contacts and power, from one bench note.** A public robot project runs from a "Hilti B 22-195 Nuron" pack and [documents](https://github.com/oscardvs/haller_ws/blob/1fa8927a025595795aa1196ea58f7c5e89c18ba2/docs/power_system.md) what its authors measured in 2026-07: five slots, `B-`, `B-`, a double-width centre slot with two data contacts, `B+`, `B+`; and 24.3 V between `B+` and `B-` with nothing connected to the data contacts: "No tool handshake is required to enable the output." One source, one pack, not confirmed by us. If true for a healthy pack, the data link is not needed to draw power, and a locked pack differs by refusing it.

**NFC.** Hilti's charger manual says "The product supports near-field communication (NFC) technology" for iOS and Android, and the exchange flowchart starts with "Customer scans the battery via app". So the state of health, and probably the lock state, can be read with a phone.

**Repair shops and copies.** Shops rebuild the older B 22 packs (before Nuron) and sell replacement boards for them. For Nuron we found adapters and packs sold as "compatible", but no replacement board, no published protocol and no shop that states it unlocks a Nuron pack.

**How CellBridge treats this material.** The second poster's details come from firmware read out of the chip. CellBridge does not read out, store or use manufacturer firmware (`LEG-1`, `LEG-2`). We treat these posts as unverified hints and would confirm anything only by listening to the contacts of a pack and charger we own.

## 3. Law that helps an owner, and how far it goes

| Law | What it gives an owner | Where it stops | How it was checked |
| --- | --- | --- | --- |
| EU Data Act, Regulation (EU) 2023/2854 | A "user" is "a natural or legal person that owns a connected product", so a company counts. Where the user cannot read the data from the product, the data holder must make readily available data accessible on a simple request, free of charge (Article 4(1)). Hilti states that Nuron tools store data on the battery and send it to the cloud when the battery is charged, covering "when and how tools are being used, error codes, charging location or battery status". | It gives data, not an unlock. Access may be limited for safety (Article 4(2)) and trade secrets (Article 4(6) to (8)). The duty to design products for direct access applies only to products placed on the market after 2026-09-12. | Articles read on an unofficial mirror ([Article 2](https://www.eu-data-act.com/Data_Act_Article_2.html), [Article 4](https://www.eu-data-act.com/Data_Act_Article_4.html), [Article 50](https://www.eu-data-act.com/Data_Act_Article_50.html)); Hilti's statement read on its [cordless FAQ](https://www.hilti.co.uk/content/hilti/E1/GB/en/support/info-center/cordless-faq.html). Applies since 2025-09-12. |
| EU Batteries Regulation, (EU) 2023/1542, Article 11(8) | "software shall not be used to impede the replacement of a portable battery or LMT battery, or of their key components, with another compatible battery or key components". The Commission's guidelines name parts pairing as an example and end: "At all times, repair replacement should not be impeded in any way by software." For a battery of several cells, "a cell is considered to be compatible if it does not render the battery pack unsafe, while having the same technical parameters". | The end-user duty "is applicable to entire batteries, and not to individual cells". Replacing cells is covered only for light-means-of-transport batteries, by independent professionals. The guidelines speak of a product refusing a replacement battery, not of a pack that locks itself. "Key components" is not defined in the guidelines. So this is an argument, not a settled right. | Commission notice [C/2025/214](https://eur-lex.europa.eu/eli/C/2025/214/oj/eng) read in full; its successor [C/2026/5531](https://eur-lex.europa.eu/eli/C/2026/5531/oj/eng) has the same section 5.3 (read in Spanish). Article 11(8) and the date in Article 96 read in the Official Journal text through a browser on 2027-01-02. Applies from 2027-02-18. |
| EU Repair Directive, (EU) 2024/1799 | Bans contract terms and hardware or software techniques that impede repair, unless justified. | Only for consumers and only for the goods in its Annex II. Cordless power tools are not on that list: it names washing machines, dishwashers, fridges, displays, welding equipment, vacuum cleaners, servers, phones and tablets, tumble dryers, and goods with light-means-of-transport batteries. | Commission [summary](https://commission.europa.eu/law/law-topic/consumer-protection-law/directive-repair-goods_en) and Annex II read in the Official Journal text through a browser on 2027-01-02. Applies since 2026-07-31. |
| EU Computer Programs Directive, 2009/24/EC | A lawful user may observe and test how a program works, and decompile for interoperability. Listening to a data link is the mildest form. | It does not permit defeating a protection measure. | From memory; not re-read. |
| EU InfoSoc Directive, 2001/29/EC, Article 6 | Nothing: this is the limit. Circumventing an effective technical protection measure is prohibited. | This is why `LEG-1` stays. | From memory; not re-read. |
| Hilti's own service | An end-of-life pack is exchanged free of charge for Fleet customers and, for a purchased pack, within the "No Cost" period. | After that period the owner pays. | Hilti help centre, battery exchange cost overview (read in a browser). |

What follows for an owner of a locked pack, in this order:

1. Run the state-of-health check and note the LED pattern.
2. Ask Hilti Service why the pack is locked, and claim an exchange if the pack is inside the no-cost period.
3. Ask Hilti in writing for the pack's data under the Data Act, including error codes and the lock reason.
4. Only then consider repair, and only for a fault latch.

## 4. What CellBridge will do with a Nuron pack

| Situation | Action | Rule |
| --- | --- | --- |
| Any pack | Read and show what the pack reports, by listening only | `LEG-2` |
| Locked after an exchange, or reported lost or stolen, or a Fleet pack | Never unlocked. The pack is not known to report which of these it is, so a command that lifts one lifts all | `LEG-3` |
| Locked, reason not readable | Read only | `LEG-7` (a) |
| Fault latch, cleared by a plain command, cells pass the health gate | Reset allowed | `LEG-7` |
| Fault latch that needs a key, a signed reply, the debug port or changed firmware | Not done | `LEG-1` |
| Worn cells | Shown as worn; the health value is never rewritten | `LEG-5` |

## 5. What nobody knows yet

These need a pack, a charger and a tool on the bench:

1. Whether the two centre contacts carry CAN frames or 9600 baud serial through a CAN transceiver.
2. Whether the pack reports a lock reason, and whether an exchange lock and a fault latch can be told apart.
3. Whether a reset message exists at all, and whether any message carries a value that changes randomly from session to session (a sign of authentication).
4. What a charger does with a pack whose cells are unbalanced.
5. What the NFC tag holds, and whether the ON!Track application reads a lock reason from it.
6. Whether the pack stores why it was locked (exchange, lost or stolen).
7. Whether a locked pack still gives voltage on its power contacts.
8. Whether a charger without the data module ever sends a lock command.

### The working assumption

A Hilti shop must be able to tell a pack that was exchanged from one that was reported stolen, so the pack or Hilti's server probably holds the reason for a lock. If the pack holds it and reports it, a reset could be limited to the cases `LEG-7` allows. This is an assumption until a capture shows it.

### How to find out, cheapest step first

Use packs you own. Have one healthy pack and, if possible, one locked pack, and do every step on both: the difference between them is the finding.

1. **Write down what the pack shows.** Press the button, and hold it for more than three seconds for the health check. Note the LED colours and blink pattern.
2. **Read the NFC tag with a phone.** The thread names an ST25DV04KC tag. A free NFC reader application shows its open memory. Save the readout of both packs and compare. If an area asks for a password, leave it: do not try passwords (`LEG-1`).
3. **Look in Hilti's ON!Track application.** Scan both packs and note everything it says about status and lock.
4. **Ask Hilti for the data** under the Data Act (section 3), naming the pack's serial number, and ask why the pack is locked.
5. **Find the contacts.** Pack out of the tool, black probe on `B−`: measure the voltage of every other contact, then its resistance to `B−`. Take a photo with the values written on it. Cover the power contacts with tape while probing the others.
6. **Listen to the link.** Put a pass-through between pack and charger, with a 100 mA fuse and a 10 kΩ resistor in each tap wire, and record the data contacts with a logic analyser. A low-cost 8-channel 24 MHz analyser is enough for 9600 baud. Two contacts that mirror each other around 2.5 V mean a CAN transceiver: record both. Record a full charge, then the pack in a tool, then the locked pack on the charger.
7. **Decode.** Try 9600 baud 8N1 on the difference of the two lines first, then CAN at 125, 250 and 500 kbit/s. Match bytes against the voltage, temperature and charge current measured at the same moment.

Nothing transmits in any step, and the debug port is never touched.

### When to stop

Stop and write down what was seen, without going further, if:

- a message contains a value that changes at random from one session to the next and the other side answers with a value that depends on it (a challenge and response);
- the lock reason is only on Hilti's server and not in the pack;
- the only way forward is the debug port, a password or changed firmware.

## 6. Sources not reached

- The Data Act wording comes from a mirror site, not the Official Journal.
- Hilti's operating instructions other than the C 6-22 / C 8-22 charger manual were read only as search excerpts.
- The list of Hilti patents by inventor (Justia) refused the browser; other patents on the pack's data link may exist.
- German, Russian and Polish searches found no Nuron protocol description. GitHub has no repository on it.

All sources, with links: [Hilti sources](hilti-sources.md). For the older B 22 packs see [Hilti B 22: owner repair](hilti-b22-owner-repair.md).
- No owner report was found of Hilti refusing service for a purchased, locked pack.
