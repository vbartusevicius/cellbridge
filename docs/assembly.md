# Assembly and first power-up

For the first units: one base and one Makita adapter. You need a Makita pack twice: in section 6 to find the contacts of the terminal block, and at the very end.

> **Voltage.** A 60 V pack can hurt you and can burn wires. Never connect a pack to an adapter that is not bolted together. The socket of an adapter carries pack voltage as soon as a pack is on it, also without the base. The bare blades of a terminal block do the same: a metal tool across them is a short circuit that burns and sprays metal. Take off rings and watch, and wear glasses.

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
| Carrier (`_upper`), shoe (`_lower`), terminal clamp (`_clamp`) | 1 each | adapter |
| Display GMT024-08-SPI8P, clear lens 52.2 × 40.0 × 0.75 mm, foam gasket 0.45 mm | 1 each | lid |
| DC socket CUI PJ-002AH | 1 | base board, J5 |
| Makita charger terminal block 643832-8 | 1 | adapter |
| Screws M3×16 / M3×6 / M2×4, pan head | 4 / 4 / 4 | lid / base board / display |
| Screws M3×12, cap head, and heat-set inserts M3×5.7 | 4 / 4 | adapter halves |
| Screws M2.5×6 for plastic | 4 | adapter board |
| Silicone wire 26 AWG, 60 mm | 8 | display |
| Silicone wire 14 AWG, red and black, 60 mm | 1 each | adapter |
| Silicone wire 24 AWG, 60 mm | 4 | adapter |
| Cable ties 2.5 mm | 2 | adapter |

Tools: soldering iron, flush cutter, multimeter, bench supply with a current limit, 2 mm and 2.5 mm hex keys, small screwdriver, a USB-C data cable, and a USB-C lead with bare + and − ends for the bench supply.

The print files (`.stl`) are in `hardware/releases/evt-reva/enclosure/`, those of the adapter and of the dock cover in its folders `adapters` and `accessories`. Print the bumper and the dock cover in TPU. Order the tray as an MJF or SLS print in nylon (PA12): its two latches are printed in place with gaps of 0.6 to 0.7 mm, and with a filament printer they can fuse to the case. The other parts can be PETG or ASA.

**Do not print the shoe and the clamp yet.** They have not been compared with a real Makita pack and terminal block. The end stop of the shoe, the opening for the pack's latch and the pocket for the block are the places that can be wrong. Measure them first; everything else can be printed.

The clamp presses on the block's shoulder. Measure from the seat of the block to the top of the shoulder. If it is not 4.0 mm, change `TERMINAL_SHOULDER` in `mechanical/cad/adapters.py`, run `docker compose run --rm -T cad "python3 mechanical/cad/adapters.py"` and print the shoe and the clamp from the new files. Both follow this number.

## 2. Solder the dock connectors

The base gets the header, the adapter gets the socket. Both must stand square and flat on the board: they are the only thing that lines the two boards up electrically.

| Board | Part | Put it on | Solder it on |
|---|---|---|---|
| Base | header C42372517 | the underside, long pins pointing away from the board | the top side |
| Makita adapter | socket C22373914 | the top side, where the parts are | the underside |

1. Push the part in until its plastic touches the board. Solder **one** pin in the middle.
2. Look along the board from two sides. If the part leans or stands off, melt that pin again and press it down.
3. Solder the other 17 pins and look for bridges.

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
10. Press both latch buttons at the bottom of the long sides. They must move about 2 mm and spring back.
11. Pull the bumper over the base **from the lid side** until its bead snaps into the grooves on both long sides. Its two windows leave the latch buttons free. Press the buttons again: they must still spring back.

The screws cut their own thread. Turn them back until they drop into the old thread before you tighten them again.

## 6. Assemble the Makita adapter

1. Melt the four inserts into the shoe, flush with its top face.
2. **Find the contacts of the terminal block.** **This is a live pack: nothing metal may touch two blades.** Put the block on a pack, without any wires. Hold one probe at a time and measure which blades carry the pack voltage: those are + and −. Mark the + blade with a pen and take the block off the pack.
   The two contacts needed for the pack's data belong to its **yellow connector**. Count its positions from the side of the − contact: position 1 is the one closest to it. **1W is position 2, EN is position 6** ([source](https://github.com/rosvall/makita-lxt-protocol#yellow-connector)). Find the contacts of your block that touch these two, with the block on the pack. If your block has none there, use a separate yellow connector; both halves are sold on AliExpress.
3. Solder the wires to the adapter board. Put each wire in **from the underside** and solder it on the top side, where the names are printed: the wires leave downwards to the block.

   | On the board | Wire | To |
   |---|---|---|
   | B+ | 14 AWG red | + blade |
   | B− | 14 AWG black | − blade |
   | 1W | 24 AWG | contact on position 2 of the yellow connector |
   | EN | 24 AWG | contact on position 6 of the yellow connector |
   | STAR, TH | – | leave off: no source names their contacts, and the firmware does not need them |

   Cut the ends on the top side to less than 2 mm. On the underside, bend every wire flat close to the board: the clamp starts 6.5 mm below it.
4. Push the board into the carrier from below, socket up. It has one cut corner and fits one way only. Fix it with four M2.5×6 screws.
5. Put the terminal block into the shoe, lay the clamp across it and tie the wires to the clamp with the two cable ties.
6. Solder the wires to the blades.
7. Put carrier and shoe together without pinching a wire. Fit four M3×12 screws from the dock side.
8. **Stop here and measure from the blades to the socket.** Swapped + and − do not blow the fuse. They heat the base with about 11 W until something fails. Do not dock before all four lines are right.

   | Between | Expected |
   |---|---|
   | + blade and sockets 1–3 | connected |
   | − blade and sockets 6–8 | connected |
   | + blade and − blade | not connected |
   | + blade and sockets 11–18 | not connected |

## 7. First docking, without a battery

Never have a pack on the adapter during the first docking, and never tilt the base onto the pins.

1. Hold the adapter so that the single guide post points to the left, where the USB-C socket is. Two posts are on the right.
2. Lower the base straight down and press. The posts go in first, then the pins, then both latches click. It must sit flat. Pull gently: the adapter must stay on.
3. If it stops about 7 mm before it is down, the adapter is the wrong way round. Never force it.
4. Power the base through USB-C and open the console. A new adapter does not know its brand yet: the display shows `new adapter`. Type `brand 1` (Makita).
5. The base loads the firmware into the adapter by itself. The display shows the progress. **Do not lift the base or unplug it until the display shows `adapter ok`.** Losing power in the first seconds can lock the adapter's chip for good. If the display shows `adapter flash FAIL`, take the base off and dock again.
6. `status` must now show `"adapter_vendor":1`. `msg` stays at `Pack comms timeout`, because there is no pack.

To take the base off, squeeze the two buttons on its long sides with one hand and lift it straight up. Put the cover on the empty dock.

## 8. First tests with power on the pack side

Use a bench supply before a real pack.

1. Take the adapter off the base. Connect a bench supply set to **18 V, 0.1 A** to the + and − blades. The current must stay below 5 mA.
2. Leave the supply at 0.1 A and dock the base, powered through USB-C. If the bench supply goes into current limit, switch it off: + and − are swapped or shorted.
3. `status` must show `ina_mv` between 17700 and 18300. `pack_mv` is a second, coarser measurement; it must be within 5 % of `ina_mv`.
4. Type `arm pulse`, then `confirm`. The base must **refuse**: nothing tells it the cell voltages. The current must not jump.
5. Take the base off and put a healthy, half-charged 18 V pack on the adapter. Before docking, measure 1W and EN to − on the adapter board: stop if one is above 5 V.
6. Dock again and type `status`. Compare `pack_mv` with the multimeter. A pack that answers also shows `cell_mv`, `temp_c`, `model`, `charges`, `locked`, `fault` and `cell_failure`. The cells must add up to about the pack voltage, and the model must match the label.
7. If `msg` shows `Pack comms timeout`, check the two wires first. Note the model of the pack and the result either way.

The load pulse has no test mode yet, so it can't be measured with a bench supply. Do not use pulse, wake, balance or reset on a real pack before that test exists and has passed.

Do not store a pack on an adapter. Some adapters draw a small current from it all the time, also without the base.

After every firmware update of the base, dock the adapter **without** a pack first: the base may load the adapter again.

Stop and note what you see if a part gets hot or the voltage differs. Write results into `bench/results/`.

### Milwaukee M18: the first pack

Do steps 1 to 4 above first, with `brand 2` instead of `brand 1`. J2 is the pack's contact next to −, J1 the one next to +.

1. Bench supply on the blades, base docked, no pack: J2 to − must read below 0.5 V. Set the meter to MAX and type `status`: J2 goes to about two thirds of the supply voltage (12 V at 18 V) for less than half a second and falls back. If it stays high, stop: a pack would count that as a charge.
2. Take the base off and put a healthy, half-charged pack on the adapter. J2 to − must read below 1 V.
3. Dock the base, set the meter on J2 to MAX and type `status` once. **If it shows more than about 13 V, stop** and replace R6 and R7 with higher values. Published adapters reach about 9 to 12 V.
4. A pack that answers shows `cell_mv`, `temp_c`, `model` and `charges`. The five cells must add up to about `pack_mv`, and `model` must match the label, for example `XC 5.0Ah`. The temperature is a rough estimate.
5. If `msg` shows `Pack comms timeout`, check that J1 and J2 are not swapped, and note the model of the pack.

**Written, but never tried on a real pack:** reading a Makita LXT, Makita XGT, Milwaukee or HiKOKI pack. Old Makita LXT packs with an F0513 chip can show the charge count and lock state at most, no cell voltages.

**Not possible:** clearing a lock. The firmware sends only commands that read.

**Not proven yet:** resetting real packs, the fit of the printed rails, and the resistance reading, which is only a computed estimate until it is calibrated.
