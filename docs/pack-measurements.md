# Battery packs: sizes used for the adapter cases

Tool makers do not publish drawings of their packs. The sizes in `mechanical/cad/adapters.py` were read from adapters that other people have printed and use, and from photos. **No pack has been measured for CellBridge yet.** Only sizes were taken from these sources, no files.

Print the fit piece of a brand first (`adapter_<brand>_fit.stl`, the channel without the rest of the case). It costs little and shows in a minute whether the rest is worth printing.

## Check the fit piece

Without tabs in it, on a pack:

1. The pack slides in by hand, without force, up to the stop.
2. Its latch clicks, and the piece can't be pulled off without pressing the pack's button.
3. The piece moves up and down by less than about 0.5 mm.
4. Look through the slots in the deck: under each slot is the metal of a contact, in the middle of the slot. **Do not put anything metal into the slots.**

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
| DeWalt | [3D model of a DCB183 pack](https://github.com/donpivo/DewaltXR_BatteryConnector) | the same model, [photo of the contacts](https://www.gearhack.com/myink/ViewPage.php?file=docs%2FPower+Tools%2FBattery+Conversion%2FDeWALT+20V+MAX+Power+Tools+Battery+Interface) | the model slides into our shoe and latches in CAD |

The flat tab is TE 62409-1, from its customer drawing C-62409 rev S.

## DeWalt: only + and − for now

Three slots of this pack hold two contacts each, one above the other: `TH`/`ID`, `C1`/`C2` and `C3`/`C4`. A plain tab would join both, and joining `C1` and `C2` shorts a cell. So the shoe covers these slots, and this adapter gets no cell voltages and no temperature yet: the base then only shows the pack voltage and refuses everything that sends current. The missing part is a thin contact with separate metal at two heights. It needs one more measurement: the height at which the upper contact ends and the lower one begins.
