# Assembly and first power-up

For the first units: one base and one Makita adapter. The other adapters are built the same way. You need a pack twice: to check the fit piece, and at the very end.

> **Voltage.** A 60 V pack can hurt you and can burn wires. Never connect a pack to an adapter that is not bolted together. The socket of an adapter carries pack voltage as soon as a pack is on it, also without the base. The contacts of a pack do the same: a metal tool across them is a short circuit that burns and sprays metal. Take off rings and watch, and wear glasses.

**Left** and **right** are seen from above, with the display facing you and the USB-C socket on the left.

![Exploded view](assets/cellbridge_stack_assembly.png)

## 1. Parts

| Part | Quantity | For |
|---|---|---|
| Base board, assembled | 1 | |
| Makita adapter board, assembled | 1 | |
| Pin header 2×9, LCSC C42372517 | 1 | base board, J1, underside |
| Socket 2×9, LCSC C22373914 | 1 | adapter board, J1, top side |
| Tray, lid, bumper (TPU), dock cover (TPU) | 1 each | base |
| Fit piece (`_fit`), then carrier (`_upper`), shoe (`_lower`), clamp (`_clamp`) | 1 each | adapter |
| Display GMT024-08-SPI8P, clear lens 52.2 × 40.0 × 0.75 mm, foam gasket 0.45 mm | 1 each | lid |
| DC socket CUI PJ-002AH | 1 | base board, J5 |
| Flat tabs TE 62409-1 | Makita LXT 2, Milwaukee 4, HiKOKI 5, DeWalt 5, Makita XGT 4 | adapter |
| Crimped tabs TE 160923-2 | 2 | adapter for DeWalt only |
| Yellow signal plug with six wires | 1 | adapter for Makita LXT only |
| Screws M3×16 / M3×6 / M2×4, pan head | 4 / 4 / 4 | lid / base board / display |
| Screws M3×12, cap head, and heat-set inserts M3×5.7 | 4 / 4 | adapter halves |
| Screws M2.5×6 for plastic | 4 | adapter board |
| Silicone wire 26 AWG, 60 mm | 8 | display |
| Silicone wire 14 AWG, red and black, 100 mm | 1 each | adapter |
| Silicone wire 24 AWG, 100 mm | Milwaukee 2, HiKOKI 3, DeWalt 5, Makita XGT 2 | adapter |
| Heat-shrink tube 4.8 mm and 1.6 mm, 15 mm per tab | | adapter |
| Kapton tape | 40 mm | adapter board |
| Cable ties 2.5 mm | 2 | adapter |

Tools: soldering iron, flush cutter, tweezers, a caliper, a crimping tool for open barrels (DeWalt only), multimeter, bench supply with a current limit, 2 mm and 2.5 mm hex keys, small screwdriver, a USB-C data cable, and a USB-C lead with bare + and − ends for the bench supply.

The print files (`.stl`) are in `hardware/releases/evt-reva/enclosure/`, those of the adapter and of the dock cover in its folders `adapters` and `accessories`. Print the bumper and the dock cover in TPU. Order the tray as an MJF or SLS print in nylon (PA12): its two latches are printed in place with gaps of 0.6 to 0.7 mm, and with a filament printer they can fuse to the case. The shoe and the fit piece have lips that hang free: order them in the same nylon, or print them deck down in PETG or ASA with supports in the channel. The other parts can be PETG or ASA. Print the clamp with its flat top on the bed.

**Print the fit piece first** (`adapter_<brand>_fit.stl`), not the whole shoe. Its sizes come from other people's adapters, not from a pack measured for CellBridge. [Battery packs](pack-measurements.md) says what to check on it. Print the shoe and the clamp when it fits.

## 2. Solder the dock connectors

The base gets the header, the adapter gets the socket. Both must stand square and flat on the board: they are the only thing that lines the two boards up electrically.

| Board | Part | Put it on | Solder it on |
|---|---|---|---|
| Base | header C42372517 | the underside, long pins pointing away from the board | the top side |
| Makita adapter | socket C22373914 | the top side, where the parts are | the underside |

1. Push the part in until its plastic touches the board. Solder **one** pin in the middle.
2. Look along the board from two sides. If the part leans or stands off, melt that pin again and press it down.
3. Solder the other 17 pins and look for bridges.
4. On the adapter board, cut the tails of the socket to less than 1.5 mm and cover them with Kapton tape. The red battery wire passes close to them, and an adapter has no fuse.

**Pin numbers.** They zigzag between the two rows. The number 1 pin has a square pad.

```text
from above (adapter, socket up;           base turned over like a page
or looking through the base):             (header towards you):

 1  3  5  7  9 11 13 15 17                17 15 13 11  9  7  5  3  1
 2  4  6  8 10 12 14 16 18                18 16 14 12 10  8  6  4  2
```

Pins 4, 5, 9 and 10 are not connected.

## 3. Test the base board before it goes into the case

1. Look at the board under a lamp. Check the direction of the parts against the picture of the board in the [README](../README.md).
2. Solder the DC socket into J5. Cut its tails on the underside to less than 2 mm. Leave the display out.
3. With the multimeter, measure resistance on the dock pins.

   | Between | Expected |
   |---|---|
   | pins 1–3 (battery +) and pins 6–8 (battery −) | more than 50 kΩ after a few seconds |
   | pins 1–3 (battery +) and pin 11 (ground) | more than 50 kΩ after a few seconds |
   | pin 13 (adapter 3.3 V) and pin 11 | no short |

   Pins 6–8 and pin 11 are joined by the 10 mΩ shunt, so they read as connected.
4. Set the bench supply to **5.0 V, 0.3 A** and feed it through the USB-C socket. If the supply goes into current limit, switch off and look for a hot part.
5. Measure on the board, against TP4 (GND):

   | Point | Expected |
   |---|---|
   | output side of L2 | 3.2 to 3.4 V |
   | pin 12 and pin 13 of the dock | 0 V |
   | pins 1–3 of the dock | 0 V |

6. Raise the limit to 1 A: with Wi-Fi on, the board takes short peaks of about 0.5 A.

## 4. Load the firmware

1. Build it: `docker compose run --rm -T fw "bash scripts/fw_build.sh"`.
2. Install the loader once on your computer. It brings the console program with it:

   ```bash
   python3 -m venv ~/esptool-env
   source ~/esptool-env/bin/activate      # again in every new terminal
   pip install esptool
   ```

3. Connect the board to the computer with a USB-C data cable and run the first-load command, in the project folder, from [firmware/README.md](../firmware/README.md#commands).
4. If the computer finds no port, short TP3 to TP4 while you plug in the cable. Remove the short, load, then unplug and plug in again.
5. Open the console: `python3 -m serial.tools.miniterm /dev/cu.usbmodem*`. Press Enter to see the prompt `cellbridge>`. Ctrl+] leaves it.
6. Type `status`. It must show:

   | Field | Expected |
   |---|---|
   | `ina228` | `ok` |
   | `flash_id` | six digits, not `000000` and not `ffffff` |
   | `msg` | `No keyed adapter detected`: correct, nothing is docked |
   | `ina_mv` | near 0 |

7. Type `selftest`. The last item must be `ALL:ok`.
8. Dock pin 12 must be at 0 V. Pin 13 is switched on for a few milliseconds once a second while the base looks for an adapter, so a multimeter shows about 0 V and may flicker. A steady 3.3 V is a fault.

Do not go on if `selftest` reports the INA228 alert as failed: it is what stops a load pulse that goes wrong.

## 5. Assemble the base

1. **Display wires.** Compare the names printed on the display with this table. If they differ, follow the names, not the numbers.

   | J4 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
   |---|---|---|---|---|---|---|---|---|
   | Signal | GND | VCC | SCL | SDA | RST | DC | CS | BL |

   Solder the eight wires straight into the holes of J4 and of the display. Plugs are too tall. Cut the tails on the underside of the board to less than 2 mm.
2. Power the board again. The display must show `no adapter` and the name and password of the board's Wi-Fi. If it is upside down or black on white, try `display 0`, `display 1`, `display 2` and `display 3` in the console, once the display lies the way it will sit in the case: header to the right. The base remembers the last one.
3. **Protective lacquer.** After the test, coat the board with acrylic lacquer. Mask J1, J2, J5, the three buttons, the three LEDs and TP1 to TP4. Let it dry as its label says.
4. Peel one side of the foam gasket and stick it onto the rim of the window from outside. Peel the other side and press the lens onto it.
5. Hold the display from inside against the lid, connector edge to the right, and fix it with four M2×4 screws. Tighten them by hand only.
6. Lay the board into the tray, dock pins down, USB-C to the left. Fix it with four M3×6 screws.
7. Fold the display wires flat between lid and board. Keep them away from the three button stems on the right.
8. Close the lid and fix it with four M3×16 screws.
9. Press each button. It must click and come back. If one stays down, open the lid and shorten its stem by 0.1 to 0.2 mm.
10. Press both latch buttons at the bottom of the long sides, near opposite corners. They must move about 1.5 mm and spring back.
11. Pull the bumper over the base **from the lid side** until its bead snaps into the grooves on both long sides. Its two windows leave the latch buttons free. Press the buttons again: they must still spring back.

The screws cut their own thread. Turn them back until they drop into the old thread before you tighten them again.

## 6. Assemble the adapter

1. Melt the four inserts into the shoe, flush with its top face.
2. Try a tab in every slot: it must drop in until its shoulders sit, and stand 7 mm out of the deck below. Clean the slot with a small file if it is tight. Take the tabs out again.

   > **DeWalt: the three middle tabs must stand out only 3 mm, never more than 3.3 mm.** Their seats are higher on purpose. Never file these seats: a tab that goes deeper shorts a cell of the pack.
3. Solder the wires to the adapter board. Put each wire in **from the underside** and solder it on the top side, where the names are printed: the wires leave downwards to the tabs.

   **HiKOKI and Makita XGT:** first measure the pack's small contacts as the [architecture](architecture/system-architecture.md) describes. Solder these wires only when the values are right.

   **DeWalt:** first do the check for its [contacts at two heights](pack-measurements.md#dewalt-contacts-at-two-heights). If it fails, use only the tabs for B+ and B−, and leave the other five tabs out of the shoe altogether.

   | On the board | Wire | To |
   |---|---|---|
   | B+ | 14 AWG red | + tab |
   | B− | 14 AWG black | − tab |
   | Makita LXT: 1W, EN | wires of the yellow plug | positions 2 and 6 |
   | Milwaukee: J1, J2 | 24 AWG | tab next to +, tab next to − |
   | HiKOKI: T, V, LS | 24 AWG | the three tabs from + to −, in this order |
   | Makita XGT: TR, DS | 24 AWG | TR: single tab, next to the pack's release button; DS: tab in line with + and − |
   | DeWalt: TH, C1, C3 | 24 AWG | the three middle tabs from + to −, in this order |
   | DeWalt: C2, C4 | 24 AWG | the two crimped tabs: C2 in the middle, C4 on the side of − |

   Leave every other hole empty. On the yellow plug, position 1 is the one closest to the − tab ([source](https://github.com/rosvall/makita-lxt-protocol#yellow-connector)). Insulate its other four wires.

   Cut the ends on the top side to less than 2 mm. On the underside, bend every wire flat close to the board: the clamp starts 6.5 mm below it (DeWalt 4.7 mm).
4. Push the board into the carrier from below, socket up. It has one cut corner and fits one way only. Fix it with four M2.5×6 screws.
5. Find the + side. Look at the shoe from above, with its open end on the right: + is the upper tab for every brand. This comes from photos and other people's adapters, so section 8 measures it on your pack before the first docking.
6. Push both cable ties through the clamp: down one slot, along the groove on the underside, up the next.
7. Thread every wire through the clamp **before** you solder its tab: the clamp is a closed frame and can't go on later. Hold the clamp under the board with its grooves facing down and its cable ties on the right. Lead each wire down through the window, on the right side of the rib of its tab. Lead the red wire around the end of the socket, not across its pins.
8. Slide a piece of heat-shrink over each wire, solder the wire to the right leg of its tab and shrink the tube over the joint. Shorten a wire if it is too long to fold. Solder outside the shoe: the heat melts the plastic.

   DeWalt: the wires for C2 and C4 do not go through the window. Lead them past the left edge of the clamp and crimp a tab onto each. Check the crimp with a firm pull.
9. DeWalt only: lower each crimped tab into its deep pocket on the left, blade to the right and on edge, open sides of the two crimps facing away from each other: C2 towards +, C4 towards −. Use tweezers. Push it to the right until its shoulders touch the wall. The blade must stand 6 mm out of the wall below the deck. Lay the wire upwards behind the crimp.

   Drop the other tabs into their slots. Lower the clamp over them, with its ribs between the legs, until it lies flat on the shoe. On the DeWalt clamp two feet go into the deep pockets and lock the crimped tabs: if it does not go down, push these tabs further to the right, and look for a wire under a foot. Close the cable ties around the wires.
10. Makita LXT only: press the yellow plug into its opening from above, wires up. Try the pack once, take it off, and fix the plug with hot glue: nothing else keeps it from moving up.
11. Put carrier and shoe together without pinching a wire. Fit four M3×12 screws from the dock side.
12. **Stop here and measure from the tabs to the socket.** Swapped + and − do not blow the fuse. They heat the base with about 11 W until something fails. Do not dock before all four lines are right.

   | Between | Expected |
   |---|---|
   | + tab and sockets 1–3 | connected |
   | − tab and sockets 6–8 | connected |
   | + tab and − tab | not connected |
   | + tab and sockets 11–18 | not connected |
   | each signal tab and the tabs beside it | not connected |
   | DeWalt: C1 and C2, C3 and C4 | not connected |

   DeWalt: measure once more how far the three middle tabs stand out of the deck: 3 mm, never more than 3.3 mm.

## 7. First docking, without a battery

Never have a pack on the adapter during the first docking, and never tilt the base onto the pins.

1. Hold the adapter so that the single guide post points to the left, where the USB-C socket is. Two posts are on the right.
2. Lower the base straight down and press. The posts go in first, then the pins, then both latches click. It must sit flat. Pull gently: the adapter must stay on. The hooks are in the middle of the long sides and calculated for packs up to 2.1 kg, not tested yet: until then, carry a heavy pack with a hand under it.
3. If it stops about 7 mm before it is down, the adapter is the wrong way round. Never force it.
4. Power the base through USB-C and open the console. A new adapter does not know its brand yet: the display shows `new adapter`. Type `brand 1` (Makita).
5. The base loads the firmware into the adapter by itself. The display shows the progress. **Do not lift the base or unplug it until the display shows `adapter ok`.** Losing power in the first seconds can lock the adapter's chip for good. If the display shows `adapter flash FAIL`, take the base off and dock again.
6. `status` must now show `"adapter_vendor":1`. `msg` stays at `Pack comms timeout`, because there is no pack.

To take the base off, squeeze the two buttons on its long sides with one hand and lift it straight up. Put the cover on the empty dock.

## 8. First tests with power on the pack side

Use a bench supply before a real pack.

1. Take the adapter off the base. Connect a bench supply set to **18 V, 0.1 A** to the + and − tabs. The current must stay below 5 mA.
2. Leave the supply at 0.1 A and dock the base, powered through USB-C. If the bench supply goes into current limit, switch it off: + and − are swapped or shorted.
3. `status` must show `ina_mv` between 17700 and 18300. `pack_mv` is a second, coarser measurement; it must be within 5 % of `ina_mv`.
4. Type `arm pulse`, then `confirm`. The base must **refuse**: nothing tells it the cell voltages. The current must not jump.
5. Take the base off. Makita LXT only: on the pack itself, measure contacts 2 and 6 of the yellow connector to −, counted from the − side. Stop if one is above 5 V.
6. Put a healthy, half-charged pack on the adapter, with the base still off. **Measure its polarity on the socket: red probe on socket 1, black probe on socket 6.** It must read plus 18 V or so (plus 36 V for a Makita XGT or a 36 V HiKOKI pack). A minus sign means that + and − are swapped: take the pack off and never dock this adapter as it is. Do not let the probes touch two sockets.
7. Dock again and type `status`. Compare `pack_mv` with the multimeter. A pack that answers also shows `cell_mv`, `temp_c`, `model`, `charges`, `locked`, `fault` and `cell_failure`. The cells must add up to about the pack voltage, and the model must match the label.
8. If `msg` shows `Pack comms timeout`, check the signal wires first. Note the model of the pack and the result either way.

The load pulse has no test mode yet, so it can't be measured with a bench supply. The base refuses pulse and wake until that test exists and has passed. Do not use reset either.

DeWalt: the base can level the cells (`arm balance`, `confirm`). Do not start it on a real pack before you have compared the five `cell_mv` values of `status` with a multimeter on the pack's contacts: they must agree within 20 mV. Stay with the pack while it runs.

Do not store a pack on an adapter. Some adapters draw a small current from it all the time, also without the base.

After every firmware update of the base, dock the adapter **without** a pack first: the base may load the adapter again.

Stop and note what you see if a part gets hot or the voltage differs. Write results into `bench/results/`.

### Milwaukee M18: the first pack

Use `brand 2` instead of `brand 1`. J2 is the pack's contact next to −, J1 the one next to +. The closed case hides J2, so do step 1 **before** you bolt carrier and shoe together (section 6, step 11), with the tabs hanging free and well apart.

1. Dock the base on the carrier alone. Bench supply, 18 V and 0.1 A, on the + and − tabs, never a pack: J2 to − must read below 0.5 V. Set the meter to MAX and type `status`: J2 goes to about two thirds of the supply voltage (12 V at 18 V) for less than half a second and falls back. **If it shows more than about 13 V, stop** and replace R6 and R7 with higher values: published adapters reach about 9 to 12 V. If it stays high, stop too: a pack would count that as a charge.
2. On the pack itself, measure J2 to − with a 10 kΩ resistor between the two, as on the adapter: below 1 V, or stop.
3. Bolt the adapter together and do section 6, step 12, then steps 1 to 6 above. The pack must be about half charged: a full one raises J2 above 13 V.
4. Dock and type `status`. A pack that answers shows `cell_mv`, `temp_c`, `model` and `charges`. The five cells must add up to about `pack_mv`, and `model` must match the label, for example `XC 5.0Ah`. The temperature is a rough estimate.
5. If `msg` shows `Pack comms timeout`, check that J1 and J2 are not swapped, and note the model of the pack.

**Written, but never tried on a real pack:** reading a Makita LXT, Makita XGT, Milwaukee or HiKOKI pack. Old Makita LXT packs with an F0513 chip can show the charge count and lock state at most, no cell voltages.

**Not possible:** clearing a lock. The firmware sends only commands that read.

**Not proven yet:** resetting real packs, the fit of the printed rails, and the resistance reading, which is only a computed estimate until it is calibrated.
