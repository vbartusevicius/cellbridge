# Hilti sources

Sources behind [Hilti Nuron: owner repair](hilti-nuron-owner-repair.md) and [Hilti B 22: owner repair](hilti-b22-owner-repair.md), opened on 2027-01-02. "Browser" means the page was read in a real browser; some of these pages refuse automated reading.

Copies of Hilti's pages and manuals, forum posts and photos are not in this repository: they belong to their authors. They are linked here and quoted briefly in the two pages. Manufacturer firmware is neither stored nor used (`LEG-2`).

## Hilti

| Source | What it shows |
| --- | --- |
| [Why does Hilti lock the batteries](https://help.ontrack3.hilti.com/hc/en-us/articles/34399880629649-Why-does-Hilti-lock-the-batteries-Battery-Locking) (browser) | Lock command from a connected charger after an exchange; flowchart: lock or hand back |
| [How to know if the Nuron battery is End-of-Life](https://help.ontrack3.hilti.com/hc/en-us/articles/34399831852689-How-to-know-if-the-Nuron-battery-is-End-of-Life) (browser) | Built-in end-of-life check; some defects are not detected |
| [Return requirements](https://help.ontrack3.hilti.com/hc/en-us/articles/34399870401297), [cost overview](https://help.ontrack3.hilti.com/hc/en-us/articles/34399869743249), [how to exchange](https://help.ontrack3.hilti.com/hc/en-us/articles/34399849231889-How-to-exchange-your-end-of-life-battery) (browser) | Return is optional; who pays |
| [Cordless Data Module](https://help.ontrack3.hilti.com/hc/en-us/articles/38723151355025-Cordless-Data-Module-CDM-charging-cycle-and-data-sharing) (browser) | The module that links a charger to Hilti; reads data stored in the pack |
| [Operating instruction C 6-22 / C 8-22](https://www.hilti.co.uk/content/hilti/E1/GB/en/op-man.html/2275225/en) (PDF read in full) | LED tables, "locked", state-of-health check, NFC |
| [Cordless FAQ](https://www.hilti.co.uk/content/hilti/E1/GB/en/support/info-center/cordless-faq.html) | Connectivity features; answers read only as search excerpts |

## Hilti patents

| Source | What it shows |
| --- | --- |
| [EP 3 996 233 A1](https://data.epo.org/publication-server/rest/v1.2/patents/EP3996233NWA1/document.html) | Lock command from tool, charger or cloud; no unlock, no authentication |
| [US 11,437,657 B2](https://patents.google.com/patent/US11437657B2/en) (browser) | COM-High and COM-Low lines, CAN transceivers, wake-up circuit |
| [EP 3 795 302 A1](https://patents.google.com/patent/EP3795302A1/en) (browser) | Half-duplex differential link and its voltage levels |
| [EP 4 122 648 A1](https://patents.google.com/patent/EP4122648A1/en) (browser) | Regular signals, synchronisation pattern for the bit rate; withdrawn |

## People who opened packs

| Source | What it shows |
| --- | --- |
| [EEVblog: Hilti Nuron battery B22 red light blink fix](https://www.eevblog.com/forum/repair/hilti-nuron-battery-b22-red-light-blink-fix/) (browser, six posts and four photos) | Nuron board, chips, serial link claim, debug port bricks the pack |
| [YouTube: Nuron B22-255 B22-85 red light flashing](https://www.youtube.com/watch?v=GGPSC8tR2cI) (page text and comments) | Packs of 2022 flashing red; no fix |
| [haller_ws power system note](https://github.com/oscardvs/haller_ws/blob/1fa8927a025595795aa1196ea58f7c5e89c18ba2/docs/power_system.md) | Nuron contacts and 24.3 V without a handshake, measured by its authors |
| [Tool Croze: B22 pinout](https://toolcroze.com/hilti-b22-battery-pinout-wiring-diagram/) (browser) | Five contacts of an older B 22 pack |
| [Badcaps: B22 4.0 blink green](https://www.badcaps.net/forum/troubleshooting-hardware-devices-and-electronics-theory/troubleshooting-game-consoles-other-weird-devices/3283220-hilti-battery-b22-4-0-blink-green-but-not-responding) (browser) | Older pack latched; how it came back |
| [YouTube: B22 4.0 repair](https://www.youtube.com/watch?v=TVYLEUM5D6w) (page text and comments) | Same, with commenters' results |
| [werkzeug-news.de thread](https://www.werkzeug-news.de/threads/hilti-akku-reparieren-elektronik-problem.46297/) (browser) | 2017 pack refusing charge after a partial cell change |
| [Endless-Sphere thread](https://endless-sphere.com/sphere/threads/hilti-battery-repair-new-bms-and-stepdown.126342/) (browser) | 2023 pack with an extra board at the output |
| [laptopu.ro Hilti forum](https://www.laptopu.ro/community/power-tools-battery-pinout/hilti/) (search excerpt only) | Packs after about 2020 do not reset by themselves |

## Repair trade

| Source | What it shows |
| --- | --- |
| [b22-service.com](https://b22-service.com/poradnik/hilti-b22-rebuild-step-by-step), [akkuplus.de](https://akkuplus.de/Akkureparatur-Zellentausch-Hilti-B-22-33-B-22-26-B-22-52-216-Volt-Li-Ion-Akku), [lupo-baterie.pl](https://lupo-baterie.pl/en/regeneracja-hilti/100624-regeneracja-hilti-216v-li-ion-5903940307848.html) (browser) | Cell replacement for older B 22 packs as a paid service |
| [RenewSpark kit](https://renewspark.com/products/hilti-b22-6s-rebuild-kit) (browser) | Copied board and shell for older B 22 packs |

## Law

| Source | What it shows |
| --- | --- |
| [Regulation (EU) 2023/1542](https://eur-lex.europa.eu/eli/reg/2023/1542/oj/eng) (browser) | Article 11(8); applies from 2027-02-18 (Article 96) |
| [Directive (EU) 2024/1799](https://eur-lex.europa.eu/eli/dir/2024/1799/oj/eng) (browser) | Annex II has no power tools |
| Commission notices [C/2025/214](https://eur-lex.europa.eu/eli/C/2025/214/oj/eng) and [C/2026/5531](https://eur-lex.europa.eu/eli/C/2026/5531/oj/eng) (PDF) | Guidelines on battery removability and replaceability |
| Data Act, Regulation (EU) 2023/2854: [Article 2](https://www.eu-data-act.com/Data_Act_Article_2.html), [Article 4](https://www.eu-data-act.com/Data_Act_Article_4.html), [Article 50](https://www.eu-data-act.com/Data_Act_Article_50.html) (mirror, not the Official Journal) | Who is a user; access on request; dates |

## Not found

No published Nuron protocol, captured message or reset command; no GitHub repository on it; no shop that states it unlocks a Nuron pack. Searches in German, Russian and Polish added nothing.

## Archived copies

Snapshots in the Internet Archive and on archive.ph, in case a page changes or disappears. Each was checked on 2027-01-02 to show the page we quote: the Internet Archive ones by searching for the quoted text, the archive.ph ones by the owner in a browser. A snapshot older than that date may differ from the page we read.

| Page | Snapshot |
| --- | --- |
| Hilti: Battery Locking | [2026-12-14](https://web.archive.org/web/20261214125929/https://help.ontrack3.hilti.com/hc/en-us/articles/34399880629649-Why-does-Hilti-lock-the-batteries-Battery-Locking) |
| Hilti: End-of-Life | [2025-09-13](https://web.archive.org/web/20250913113734/https://help.ontrack3.hilti.com/hc/en-us/articles/34399831852689-How-to-know-if-the-Nuron-battery-is-End-of-Life) |
| Hilti: How to exchange | [2025-09-13](https://web.archive.org/web/20250913102848/https://help.ontrack3.hilti.com/hc/en-us/articles/34399849231889-How-to-exchange-your-end-of-life-battery) |
| Hilti: Cordless Data Module | [2025-10-18](https://web.archive.org/web/20251018142852/https://help.ontrack3.hilti.com/hc/en-us/articles/38723151355025-Cordless-Data-Module-CDM-charging-cycle-and-data-sharing) |
| Hilti: operating instruction C 6-22 / C 8-22 | [2025-10-10](https://web.archive.org/web/20251010081424/https://www.hilti.co.uk/content/hilti/E1/GB/en/op-man.html/2275225/en) |
| Hilti: cordless FAQ | [2027-01-02](https://web.archive.org/web/20270102133150/https://www.hilti.co.uk/content/resources/faqs/local/cordless-faq) |
| EEVblog thread | [2027-01-02](https://web.archive.org/web/20270102133345/https://www.eevblog.com/forum/repair/hilti-nuron-battery-b22-red-light-blink-fix/) |
| werkzeug-news.de thread | [2027-01-02](https://web.archive.org/web/20270102134101/https://www.werkzeug-news.de/threads/hilti-akku-reparieren-elektronik-problem.46297/) |
| Tool Croze: B22 pinout | [2027-01-02](https://web.archive.org/web/20270102133812/https://toolcroze.com/hilti-b22-battery-pinout-wiring-diagram/) |
| Hilti: return requirements | [2027-01-02](https://archive.ph/OLgkS) |
| Hilti: cost overview | [2027-01-02](https://archive.ph/MvG2L) |
| Badcaps thread | [2027-01-02](https://archive.ph/G78Iz) |
| Endless-Sphere thread | [2027-01-02](https://archive.ph/jpS3S) |
| haller_ws power system note | [2027-01-02](https://archive.ph/blyzA) |
| laptopu.ro Hilti forum | [2027-01-02](https://archive.ph/dHQce) |
| b22-service.com rebuild steps | [2027-01-02](https://archive.ph/7IPJk) |
