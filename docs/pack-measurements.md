# Battery packs: sizes used for the adapter cases

Tool makers do not publish drawings of their packs. The sizes in `mechanical/cad/adapters.py` were read from adapters that other people have printed and use, and from photos. **No pack has been measured for CellBridge yet.** Only sizes were taken from these sources, no files.

Print the fit piece of a brand first (`adapter_<brand>_fit.stl`, the channel without the rest of the case). It costs little and shows in a minute whether the rest is worth printing.

## Check the fit piece

Without tabs in it, on a pack:

1. The pack slides in by hand, without force, up to the stop.
2. Its latch clicks, and the piece can't be pulled off without pressing the pack's button.
3. The piece moves up and down by less than about 0.5 mm.
4. Look through the slots in the deck (DeWalt: also through the two slots in the stop wall): under each slot is the metal of a contact, in the middle of the slot. **Do not put anything metal into the slots.**

If one of these is wrong, measure the pack as below and change the numbers of that brand in `ADAPTER_SPECS`.

## Measure a pack

Use a caliper with **plastic** jaws, or cover the contacts with tape: metal across two contacts is a short circuit. Look at the pack from above, contacts up.

| | Measure | Milwaukee M18, value used |
|---|---|---|
| A | width of the rails, outside to outside | channel 47.5 mm |
| B | width of the neck below the rails | opening 38.0 mm |
| C | from the top of the pack to the underside of the rails | 8.25 mm |
| D | from the front end of the rails to the raised back of the pack | shoe 61 mm long |
| E | from the front end of the rails to the front edge of the contact slots | 11.5 mm |
| F | length of a contact slot | 10.5 mm |
| G | from the middle of the − slot to the middle of the + slot | 22.5 mm |
| H | from the middle of the pack to J2 and to J1 | 5.63 mm each |
| I | from the front end of the rails to the front and the back of the side latches | pocket 44.5 to 56.5 mm |
| K | how deep below the top the metal of a contact begins | the tab reaches 7.1 mm deep |

A and B must be about 0.3 to 0.6 mm smaller than the value used, C about 0.2 to 0.5 mm.

## Where the numbers come from

| Pack | Rails and latch | Contacts | How sure |
|---|---|---|---|
| Milwaukee M18 | [holder 219711](https://www.printables.com/model/219711), [M18-Battery-Clip](https://github.com/retrobuiltRyan/M18-Battery-Clip) | [m18-usb-interface](https://github.com/fred314159265/m18-usb-interface) board, [photos of the PCB clip](https://github.com/retrobuiltRyan/M18-Battery-PCB-Clip) | two sources agree |
| Makita LXT | [PocketOBI case 1833871](https://www.printables.com/model/1833871), [Tools](https://github.com/nitro3000/Tools) | the same case (−, yellow plug); + is 39 mm from − | one source for the contacts |
| Makita XGT | [clip 1056601](https://www.printables.com/model/1056601), [power supply 531289](https://www.printables.com/model/531289) | + and − from the power supply; TR and DS scaled from [a photo](https://github.com/Malvineous/makita-xgt-serial) that shows the letters TR beside its contact | TR and DS from one photo |
| HiKOKI | [mount 1910330](https://www.printables.com/model/1910330), [PocketOBI-BSL](https://github.com/TheRepairforge/PocketOBI-BSL) | the same two and a photo of a pack | the two cases differ by about 1 mm |
| DeWalt | [3D model of a DCB183 pack](https://github.com/donpivo/DewaltXR_BatteryConnector) | + and − from the same model, the others [see below](#dewalt-contacts-at-two-heights), [photo of the contacts](https://www.gearhack.com/myink/ViewPage.php?file=docs%2FPower+Tools%2FBattery+Conversion%2FDeWALT+20V+MAX+Power+Tools+Battery+Interface) | the model slides into our shoe and latches in CAD |

The flat tab is TE 62409-1, from its customer drawing C-62409 rev S. The crimped tab for DeWalt is TE 160923-2, from its customer drawing C-160923 rev B2 and TE's 3D model.

## DeWalt: contacts at two heights

Three slots of this pack hold two contacts each, one above the other. A tab that touches both `C1` and `C2` shorts a cell. So the adapter uses two kinds of tabs:

| Row | Contacts | Reached | Tab |
|---|---|---|---|
| upper | `TH`, `C1`, `C3` | from above, through the deck | TE 62409-1 on a high seat: it reaches 3 mm into the pack |
| lower | `C2`, `C4` | from the front, through the stop wall | TE 160923-2: 6.6 to 9.4 mm below the top, 6.3 mm deep |
| both | `B+`, `B−` | from above | TE 62409-1, 7 mm deep |

`ID` is not wired, and its place stays covered. On the pack a plastic bar separates the two rows at the front.

| Size used | Source |
|---|---|
| bar from about 3.8 to 5.7 mm below the top, ±0.5 mm | scaled from [a photo of a DCB206](https://www.sevarg.net/2017/04/22/dewalt-20v-max-60ah-pack-teardown/) |
| lower contacts can be reached 6.6 to 10.6 mm below the top; middle slots 5.0 mm apart | [a printed connector](https://www.printables.com/model/665518-dewalt-battery-balancing-connector) that reaches all eight contacts from the front |
| middle slots 5.07 mm apart | the same photo of the DCB206 |
| which contact is in the upper row | order of the letters on the pack; **not confirmed** |

The two sources do not agree about the bar: the connector has its own plastic from 5.0 to 6.6 mm. If the bar of a pack is that low, the lower tabs hit it and the pack does not go on. That is plastic, so nothing is shorted.

The 3D model of the DCB183 spaces the slots evenly, 5.57 mm apart. The photo contradicts it, so the shoe uses 5.1 mm.

**Check this on your pack before you solder a wire to these tabs.** The contacts always carry voltage: use thin probes, insulated up to the tip, and never touch two contacts.

1. Print the fit piece and put three tabs TE 62409-1 into its middle slots, **without a pack**. Measure how far they stand out of the deck: about 3 mm. Take them out again.
2. Look into the three middle slots of the pack from the front. There must be a plastic bar, and below it a window. Measure from the top of the pack:
   - to the top edge of the bar: at least 0.5 mm more than the tabs stand out;
   - to its bottom edge: at most 5.9 mm.
3. The bar is only about 1 mm thick, and the upper tabs stand behind it. Push a **plastic** strip, 1 mm thick, into each middle slot from above, 5 mm behind the front. It must stop at least 0.5 mm deeper than the tabs stand out.
4. If one of these is wrong, use only the tabs for `B+` and `B−` and leave the other five out of the shoe altogether.
5. Black probe on `B−`. Touch the upper contacts from above and the lower ones through the windows. On a half-charged pack:

   | Contact | Expected |
   |---|---|
   | `C1`, upper, middle slot | about 3.7 V |
   | `C2`, lower, middle slot | about 7.4 V |
   | `C3`, upper, slot next to `B−` | about 11 V |
   | `C4`, lower, slot next to `B−` | about 14.8 V |

6. If the voltages of two contacts are swapped, do not solder their wires: this design has the rows the wrong way round.
7. Measure how deep the metal of an upper contact begins. The tab reaches 3 mm. If the metal begins deeper than about 2.3 mm, the tab touches it badly or not at all.
