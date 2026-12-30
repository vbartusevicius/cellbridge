"""Base board: ESP32-S3 controller, 12-24 V and USB supplies, 0-70 V pack front end and the 18-pin adapter dock."""

from parts import (
    block,
    cap,
    clamp_bat54s,
    connect,
    diode,
    diode_1n4148w,
    diode_us1m,
    fet,
    fet_2n7002,
    make_part,
    npn_mmbt5551,
    pfet_ao3401a,
    pfet_ao4421,
    res,
    zener_12v,
)


@block("mcu")
def _mcu() -> None:
    # U1 — ESP32-S3-WROOM-1-N16R2, pinout from the module datasheet v1.8; analog inputs use ADC1 only
    esp_pins = [
        ("1", "GND"),
        ("2", "3V3"),
        ("3", "EN"),
        ("4", "IO4"),
        ("5", "IO5"),
        ("6", "IO6"),
        ("7", "IO7"),
        ("8", "IO15"),
        ("9", "IO16"),
        ("10", "IO17"),
        ("11", "IO18"),
        ("12", "IO8"),
        ("13", "IO19"),
        ("14", "IO20"),
        ("15", "IO3"),
        ("16", "IO46"),
        ("17", "IO9"),
        ("18", "IO10"),
        ("19", "IO11"),
        ("20", "IO12"),
        ("21", "IO13"),
        ("22", "IO14"),
        ("23", "IO21"),
        ("24", "IO47"),
        ("25", "IO48"),
        ("26", "IO45"),
        ("27", "IO0"),
        ("28", "IO35"),
        ("29", "IO36"),
        ("30", "IO37"),
        ("31", "IO38"),
        ("32", "IO39"),
        ("33", "IO40"),
        ("34", "IO41"),
        ("35", "IO42"),
        ("36", "RXD0"),
        ("37", "TXD0"),
        ("38", "IO2"),
        ("39", "IO1"),
        ("40", "GND"),
        ("41", "GND"),
    ]
    u1 = make_part(
        "ESP32-S3-WROOM-1-N16R2",
        "U1",
        "ESP32-S3-WROOM-1-N16R2",
        "RF_Module:ESP32-S3-WROOM-1",
        esp_pins,
        mpn="ESP32-S3-WROOM-1-N16R2",
        lcsc="C2913205",
        mfr="Espressif Systems",
    )
    connect(
        u1,
        {
            "1": "GND",
            "40": "GND",
            "41": "GND",
            "2": "P3V3_MAIN",
            "3": "ESP_EN",
            "4": "ADC_PACK_V",
            "5": "ADC_VIN_BUS",
            "6": "HV_SENSE_EN",
            "7": "INA_ALERT_N",
            "8": "I2C_DOCK_SDA",
            "9": "I2C_DOCK_SCL",
            "10": "ADAPT_NRST",
            "11": "ADAPT_BOOT0",
            "12": "I2C0_SDA",
            "13": "USB_CONN_DM",
            "14": "USB_CONN_DP",
            "17": "I2C0_SCL",
            "18": "FLASH_NCS",
            "19": "SPI_MOSI",
            "20": "SPI_SCK",
            "21": "SPI_MISO",
            "22": "LCD_CS_N",
            "23": "ADAPT_INT_N",
            "25": "LED_RGB_DIN",
            "27": "ESP_BOOT_N",
            "28": "ADAPT_VBUS_EN",
            "29": "ADAPT_3V3_EN",
            "30": "LCD_DC",
            "31": "LCD_RST_N",
            "32": "LCD_BL_PWM",
            "33": "RLY_K1_WAKE",
            "34": "WAKE_CC_EN",
            "35": "PULSE_TRIG",
            # ESP32-S3-WROOM-1 datasheet v1.8: module pin 36 = RXD0 (GPIO44), pin 37 = TXD0
            # (GPIO43) -> TP1=TXD0, TP2=RXD0 console pads are correctly named.
            "36": "UART0_RX",
            "37": "UART0_TX",
            "39": "BTN_ADC",
        },
    )

    cap("C1", "22uF", "P3V3_MAIN", "GND", pkg="1206")
    cap("C2", "100nF", "P3V3_MAIN", "GND")
    res("R1", "10k", "ESP_EN", "P3V3_MAIN")
    cap("C3", "1uF", "ESP_EN", "GND")
    res("R2", "10k", "ESP_BOOT_N", "P3V3_MAIN")

    # Flush 1.0 mm B.Cu factory console UART test pads (DNP zero-cost)
    # TP3/TP4: labelled IO0 (ESP_BOOT_N) + GND recovery pads, placed <=2.54 mm apart (lid open access)
    for tp_ref, tp_net in (("TP1", "UART0_TX"), ("TP2", "UART0_RX"), ("TP3", "ESP_BOOT_N"), ("TP4", "GND")):
        tp = make_part(
            "TP_1MM",
            tp_ref,
            tp_net,
            "TestPoint:TestPoint_Pad_D1.0mm",
            [("1", tp_net)],
            mpn="TP_1MM",
            assembly="none",
            mfr="TestPad",
        )
        connect(
            tp,
            {
                "1": tp_net,
            },
        )


@block("input")
def _barrel_input() -> None:
    # DUAL POWER INPUT (5 V USB-C + 12-24 V 5A Barrel Jack) & 2-RAIL BUCKS
    j5 = make_part(
        "DC_JACK_12_24V",
        "J5",
        "DC_IN_12_24V_5A",
        "Connector_BarrelJack:BarrelJack_Horizontal",
        [("1", "POS"), ("2", "NEG"), ("3", "SW")],
        mpn="PJ-002AH",
        assembly="hand",
        mfr="CUI Devices",
    )
    connect(
        j5,
        {
            "1": "VIN_RAW",
            "2": "GND",
            "3": "GND",
        },
    )

    diode("D1", "SMCJ26CA", anode="GND", cathode="VIN_RAW", lcsc="C19077605", mfr="hongjiacheng", footprint="Diode_SMD:D_SMC")
    f2 = make_part(
        "PPTC_3A",
        "F2",
        "3A_30V",
        "Fuse:Fuse_1812_4532Metric",
        [("1", "1"), ("2", "2")],
        mpn="1812L300/30GR",
        lcsc="C48985875",
        mfr="LUTE",
    )
    connect(
        f2,
        {
            "1": "VIN_RAW",
            "2": "VIN_FUSED",
        },
    )

    pfet_ao4421("Q1", gate="Q1_GATE", source="VIN_EXT", drain="VIN_FUSED")
    zener_12v("DZ1", anode="Q1_GATE", cathode="VIN_EXT")
    res("R3", "100k", "Q1_GATE", "GND")

    diode("D2", "SS56", anode="VIN_EXT", cathode="VIN_BUS", lcsc="C18199169", mfr="", footprint="Diode_SMD:D_SMA")

@block("usb")
def _usb_supply_switch() -> None:
    diode("D3", "SS56", anode="VBUS_USB", cathode="VIN_BUS", lcsc="C18199169", mfr="", footprint="Diode_SMD:D_SMA")

    # USB 5 V ideal-diode OR: LM74700-Q1 (C2941042, SOT-23-6, 3.2-65 V) driving
    # external N-FET Q14 AO4266E (60 V, 18 mohm @ Vgs=4.5 V, logic-level, C358681).
    # The controller regulates ~20 mV forward drop and slams the gate off in
    # <0.75 us when V(cathode) exceeds V(anode) by ~11 mV, so a hot 12-24 V barrel
    # on VIN_BUS can never back-drive the host's VBUS pin. D3 SS56 stays as the
    # passive barrel-OR fallback. FB1 (600 ohm@100 MHz bead, 80 mohm DCR) plus
    # C34 10 uF on the anode side and D12 SMBJ5.0A (600 W, 9.2 V clamp) on the
    # connector pin absorb the sub-microsecond reverse-charge spike before it can
    # reach the host cable.
    q14 = make_part(
        "AO4266E_SO8",
        "Q14",
        "AO4266E",
        "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
        [("1", "S"), ("2", "S"), ("3", "S"), ("4", "G"), ("5", "D"), ("6", "D"), ("7", "D"), ("8", "D")],
        mpn="AO4266E",
        lcsc="C358681",
        mfr="Alpha & Omega",
    )
    connect(
        q14,
        {
            **dict.fromkeys(("1", "2", "3"), "VBUS_USB"),
            **dict.fromkeys(("5", "6", "7", "8"), "VIN_BUS"),
            "4": "USB_OR_G",
        },
    )
    u9 = make_part(
        "LM74700QDBVRQ1",
        "U9",
        "LM74700QDBVRQ1",
        "Package_TO_SOT_SMD:SOT-23-6",
        [("1", "VCAP"), ("2", "GND"), ("3", "EN"), ("4", "CATHODE"), ("5", "GATE"), ("6", "ANODE")],
        mpn="LM74700QDBVRQ1",
        lcsc="C2941042",
        mfr="Texas Instruments",
    )
    connect(
        u9,
        {
            "1": "LM74700_VCAP",
            "2": "GND",
            "3": "VBUS_USB",  # EN tied to ANODE: always-on ideal diode
            "4": "VIN_BUS",
            "5": "USB_OR_G",
            "6": "VBUS_USB",
        },
    )
    cap("C33", "100nF", "LM74700_VCAP", "VBUS_USB")  # charge-pump reservoir
    cap("C34", "10uF", "VBUS_USB", "GND")
    diode("D12", "SMBJ5.0A", anode="GND", cathode="USB_J2_VBUS", lcsc="C113974", mfr="MDD", footprint="Diode_SMD:D_SMB")
    fb1 = make_part(
        "FB_2P",
        "FB1",
        "BLM31PG601SN1L",
        "Inductor_SMD:L_1206_3216Metric",
        [("1", "1"), ("2", "2")],
        mpn="BLM31PG601SN1L",
        lcsc="C16902",
        mfr="muRata",
    )
    connect(
        fb1,
        {
            "1": "USB_J2_VBUS",
            "2": "VBUS_USB",
        },
    )


@block("input_sense")
def _input_voltage_sense() -> None:
    res("R4", "100k", "VIN_BUS", "ADC_VIN_BUS")
    res("R5", "10k", "ADC_VIN_BUS", "GND")
    cap("C4", "100nF", "ADC_VIN_BUS", "GND")


@block("buck5")
def _buck_5v() -> None:
    # U2 — TPS54360BDDAR (VIN_BUS -> P5V_MAIN, 3.5 A)
    u2 = make_part(
        "TPS54360BDDAR",
        "U2",
        "TPS54360BDDAR",
        "Package_SO:TI_SO-PowerPAD-8_ThermalVias",
        [
            ("1", "BOOT"),
            ("2", "VIN"),
            ("3", "EN"),
            ("4", "RT_CLK"),
            ("5", "FB"),
            ("6", "COMP"),
            ("7", "GND"),
            ("8", "SW"),
            ("9", "PAD"),
        ],
        mpn="TPS54360BDDAR",
        lcsc="C524806",
        mfr="Texas Instruments",
    )
    connect(
        u2,
        {
            "2": "VIN_BUS",
            "7": "GND",
            "9": "GND",
            "8": "BUCK5_SW",
            "1": "BUCK5_BOOT",
            "3": "BUCK5_EN",
            "4": "BUCK5_RT",
            "5": "BUCK5_FB",
            "6": "BUCK5_COMP",
        },
    )
    res("R6", "100k", "VIN_BUS", "BUCK5_EN")
    # DZ5: TPS54360B EN abs max is only 8.4 V (SLVSBB4G p5, "Input voltage EN -0.3..8.4") while
    # VIN_BUS reaches the SMCJ26CA clamp (~43 V); 5.1 V clamp keeps EN enabled but in limits.
    diode("DZ5", "BZT52C5V1", anode="GND", cathode="BUCK5_EN", lcsc="C2117", mfr="Changjing")
    cap("C5", "10uF 50V", "VIN_BUS", "GND", pkg="1206")
    cap("C6", "100nF", "VIN_BUS", "GND")
    cap("C7", "100nF", "BUCK5_BOOT", "BUCK5_SW")
    res("R7", "150k", "BUCK5_RT", "GND")
    res("R8", "10k", "BUCK5_COMP", "BUCK5_COMP_C")
    cap("C8", "10nF", "BUCK5_COMP_C", "GND")
    res("R9", "27k", "P5V_MAIN", "BUCK5_FB")
    res("R10", "5.1k", "BUCK5_FB", "GND")
    diode("D5", "SS56", anode="GND", cathode="BUCK5_SW", lcsc="C18199169", mfr="", footprint="Diode_SMD:D_SMA")
    l1 = make_part(
        "L_10uH",
        "L1",
        "10uH",
        "Inductor_SMD:L_Changjiang_FNR5040S",
        [("1", "1"), ("2", "2")],
        mpn="FNR5040S100MT",
        lcsc="C167967",
        mfr="cjiang",
    )
    connect(
        l1,
        {
            "1": "BUCK5_SW",
            "2": "P5V_MAIN",
        },
    )
    cap("C9", "22uF", "P5V_MAIN", "GND", pkg="1206")
    cap("C10", "22uF", "P5V_MAIN", "GND", pkg="1206")


@block("buck33")
def _buck_3v3() -> None:
    # U3 — SY8089AAAC (P5V_MAIN -> P3V3_MAIN, 2 A sync buck)
    u3 = make_part(
        "SY8089AAAC",
        "U3",
        "SY8089AAAC",
        "Package_TO_SOT_SMD:SOT-23-5_HandSoldering",
        [("1", "EN"), ("2", "GND"), ("3", "LX"), ("4", "IN"), ("5", "FB")],
        mpn="SY8089AAAC",
        lcsc="C78988",
        mfr="Silergy",
    )
    connect(
        u3,
        {
            "1": "BUCK33_EN",
            "2": "GND",
            "3": "BUCK33_LX",
            "4": "P5V_MAIN",
            "5": "BUCK33_FB",
        },
    )
    res("R11", "100k", "P5V_MAIN", "BUCK33_EN")
    cap("C11", "10uF", "P5V_MAIN", "GND")
    l2 = make_part(
        "L_2u2H",
        "L2",
        "2.2uH",
        "Inductor_SMD:L_1008_2520Metric",
        [("1", "1"), ("2", "2")],
        mpn="HEI252012A-2R2M-Q8",
        lcsc="C412888",
        mfr="Chilisin",
    )
    connect(
        l2,
        {
            "1": "BUCK33_LX",
            "2": "P3V3_MAIN",
        },
    )
    res("R12", "100k", "P3V3_MAIN", "BUCK33_FB")
    res("R13", "22k", "BUCK33_FB", "GND")
    cap("C12", "22uF", "P3V3_MAIN", "GND", pkg="1206")


@block("usb")
def _usb() -> None:
    # USB-C PORT (J2) & ESD (U6) -> Direct to ESP32-S3 Native USB!
    j2 = make_part(
        "TYPE_C_16P",
        "J2",
        "USB-C",
        "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12",
        [
            ("A1", "GND1"),
            ("B12", "GND2"),
            ("B1", "GND3"),
            ("A12", "GND4"),
            ("SH", "SHIELD"),
            ("A4", "VBUS1"),
            ("B9", "VBUS2"),
            ("B4", "VBUS3"),
            ("A9", "VBUS4"),
            ("A5", "CC1"),
            ("B5", "CC2"),
            ("A6", "DP1"),
            ("B6", "DP2"),
            ("A7", "DN1"),
            ("B7", "DN2"),
            ("A8", "SBU1"),
            ("B8", "SBU2"),
        ],
        mpn="TYPE-C-31-M-12",
        lcsc="C165948",
        mfr="Korean Hroparts",
    )
    connect(
        j2,
        {
            **dict.fromkeys(("A1", "B12", "B1", "A12", "SH"), "GND"),
            **dict.fromkeys(
                ("A4", "B9", "B4", "A9"), "USB_J2_VBUS"
            ),  # connector side of FB1/D12 (VBUS_USB is the clean rail)
            "A5": "USB_CC1",
            "B5": "USB_CC2",
            "A6": "USB_CONN_DP",
            "B6": "USB_CONN_DP",
            "A7": "USB_CONN_DM",
            "B7": "USB_CONN_DM",
        },
    )
    res("R14", "5.1k", "USB_CC1", "GND")
    res("R15", "5.1k", "USB_CC2", "GND")

    u6 = make_part(
        "SRV05_4",
        "U6",
        "SRV05-4",
        "Package_TO_SOT_SMD:SOT-23-6",
        [("1", "IO1"), ("2", "GND"), ("3", "IO2"), ("4", "IO3"), ("5", "VCC"), ("6", "IO4")],
        mpn="SRV05-4",
        lcsc="C7420376",
        mfr="hongjiacheng",
    )
    connect(
        u6,
        {
            "2": "GND",
            "5": "VBUS_USB",
            "1": "USB_CONN_DP",
            "6": "USB_CONN_DP",
            "3": "USB_CONN_DM",
            "4": "USB_CONN_DM",
        },
    )
    cap("C36", "100nF", "VBUS_USB", "GND")


@block("flash")
def _snapshot_vault() -> None:
    # U4 — 16 MB SPI NOR SNAPSHOT VAULT & ADAPTER .BIN CACHE (W25Q128JVSIQ Basic)
    u4 = make_part(
        "MD25Q128SIG",
        "U4",
        "MD25Q128SIG",
        "Package_SO:SOIC-8_5.3x5.3mm_P1.27mm",
        [
            ("1", "CS#"),
            ("2", "SO"),
            ("3", "WP#"),
            ("4", "GND"),
            ("5", "SI"),
            ("6", "SCLK"),
            ("7", "HOLD#/RST#"),
            ("8", "VCC"),
        ],
        mpn="MD25Q128SIG",
        lcsc="C2832662",
        mfr="GigaDevice",
    )
    connect(
        u4,
        {
            "8": "P3V3_MAIN",
            "4": "GND",
            "1": "FLASH_NCS",
            "2": "SPI_MISO",
            "3": "P3V3_MAIN",
            "5": "SPI_MOSI",
            "6": "SPI_SCK",
            "7": "P3V3_MAIN",
        },
    )
    cap("C13", "100nF", "P3V3_MAIN", "GND")
    res("R16", "10k", "FLASH_NCS", "P3V3_MAIN")


@block("dock")
def _adapter_dock() -> None:
    # J1 — UNIVERSAL 18P (2x9) STRAIGHT-DOWN BLIND-MATE I2C + 0-75V DOCK (B.Cu!) Centered dead-center at (0, 0) — 0.000 mm 1:1 pin-for-pin match with all 5 Adapters!
    j1 = make_part(
        "DOCK_18P_VERT",
        "J1",
        "DOCK_18P_I2C_75V",
        "Connector_PinHeader_2.54mm:PinHeader_2x09_P2.54mm_Vertical",
        [
            ("1", "PACK_POS_1"),
            ("2", "PACK_POS_2"),
            ("3", "PACK_POS_3"),
            ("4", "HV_GUARD_1"),
            ("5", "HV_GUARD_2"),
            ("6", "PACK_NEG_1"),
            ("7", "PACK_NEG_2"),
            ("8", "PACK_NEG_3"),
            ("9", "SELV_GUARD_1"),
            ("10", "SELV_GUARD_2"),
            ("11", "SGND"),
            ("12", "ADAPT_VBUS"),
            ("13", "ADAPT_3V3"),
            ("14", "I2C_DOCK_SDA"),
            ("15", "I2C_DOCK_SCL"),
            ("16", "ADAPT_NRST"),
            ("17", "ADAPT_BOOT0"),
            ("18", "ADAPT_INT_N"),
        ],
        mpn="HX PZ2.54-2x9P ZZ",
        assembly="hand",
        lcsc="C42372517",
        source="or Wurth 61301821121 (Mouser 710-61301821121)",
    )
    connect(
        j1,
        {
            **dict.fromkeys(("1", "2", "3"), "PACK_POS_RAW"),
            **dict.fromkeys(("6", "7", "8"), "PACK_NEG"),
            "11": "GND",
            "12": "ADAPT_VBUS_OUT",
            "13": "ADAPT_3V3",
            "14": "I2C_DOCK_SDA",
            "15": "I2C_DOCK_SCL",
            "16": "ADAPT_NRST",
            "17": "ADAPT_BOOT0",
            "18": "ADAPT_INT_N",
        },
    )

    # External 18P Dock I2C1 pull-ups (2.2k for clean 400 kHz), ESD protection (U8), and Reset/Boot/Int pulls
    res("R19", "2.2k", "I2C_DOCK_SDA", "P3V3_MAIN")
    res("R20", "2.2k", "I2C_DOCK_SCL", "P3V3_MAIN")
    res("R21", "10k", "ADAPT_NRST", "P3V3_MAIN")
    res("R22", "10k", "ADAPT_BOOT0", "GND")
    res("R23", "10k", "ADAPT_INT_N", "P3V3_MAIN")
    u8 = make_part(
        "SRV05_4",
        "U8",
        "SRV05-4",
        "Package_TO_SOT_SMD:SOT-23-6",
        [("1", "IO1"), ("2", "GND"), ("3", "IO2"), ("4", "IO3"), ("5", "VCC"), ("6", "IO4")],
        mpn="SRV05-4",
        lcsc="C7420376",
        mfr="hongjiacheng",
    )
    connect(
        u8,
        {
            "2": "GND",
            "5": "P3V3_MAIN",
            "1": "I2C_DOCK_SDA",
            "6": "I2C_DOCK_SDA",
            "3": "I2C_DOCK_SCL",
            "4": "I2C_DOCK_SCL",
        },
    )


@block("adapter_supply")
def _adapter_supply_12_24v() -> None:
    # Switched 12-24V/5V Aux Power to Adapter (Pin 12, 1.5A PPTC + -60V/6.2A AO4421 shared w/ Q1 & Q5 -> 2.1x Vds margin!)
    pfet_ao4421("Q6", gate="Q6_G", source="VIN_BUS", drain="ADAPT_VBUS_PRE")
    # 100k over 10k: the gate also gets -4.5 V from a 5 V USB supply; DZ4 limits it at 24 V
    res("R24", "100k", "VIN_BUS", "Q6_G")
    zener_12v("DZ4", anode="Q6_G", cathode="VIN_BUS")
    # Soft start: without it the capacitors of a HiKOKI or DeWalt adapter pull a 5 V USB supply below 4 V
    cap("C35", "1uF", "VIN_BUS", "Q6_G")
    res("R25", "10k", "Q6_G", "Q6_G_R")
    npn_mmbt5551("Q7", base="Q7_B", emitter="GND", collector="Q6_G_R")
    res("R26", "10k", "ADAPT_VBUS_EN", "Q7_B")
    res("R50", "10k", "ADAPT_VBUS_EN", "GND")
    f3 = make_part(
        "PPTC_1A5",
        "F3",
        "1.5A_30V",
        "Fuse:Fuse_1812_4532Metric",
        [("1", "1"), ("2", "2")],
        mpn="1812L150/30GR",
        lcsc="C52748007",
        mfr="LUTE",
    )
    connect(
        f3,
        {
            "1": "ADAPT_VBUS_PRE",
            "2": "ADAPT_VBUS_OUT",
        },
    )


@block("adapter_3v3")
def _adapter_supply_3v3() -> None:
    # Switched 3.3 V Logic Power to Adapter (Pin 13, lets Base hard power-cycle any wedged adapter!)
    pfet_ao3401a("Q8", gate="Q8_G", source="P3V3_MAIN", drain="ADAPT_3V3")
    res("R51", "10k", "P3V3_MAIN", "Q8_G")
    fet_2n7002("Q9", gate="ADAPT_3V3_EN", source="GND", drain="Q8_G")
    res("R52", "10k", "ADAPT_3V3_EN", "GND")
    cap("C14", "100nF", "ADAPT_3V3", "GND")


@block("pack_input")
def _pack_front_end() -> None:
    # 0-70 V HV FRONT-END (250V FUSE, 70V/113V TVS, 150V HV FETs, 10 mOhm KELVIN INA228, HIGH-SIDE PACK VOLTAGE SENSE, TLC555 CMOS 5.2 ms PULSE-IR LOAD w/ 5V LEVEL-SHIFT, & SAFE WAKE)
    # The base takes at most 2 A for 5.2 ms (0.02 A2s) from the pack. The fuse opens at 13.4 A2s, before the copper from
    # the dock pins does.
    f1 = make_part(
        "FUSE_2A",
        "F1",
        "2A_250V",
        "Fuse:Fuse_2512_6332Metric",
        [("1", "1"), ("2", "2")],
        mpn="JFC2410-1200TS",
        lcsc="C136382",
        mfr="JDT Fuse",
    )
    connect(
        f1,
        {
            "1": "PACK_POS_RAW",
            "2": "PACK_POS",
        },
    )
    diode("D4", "SMCJ70CA", anode="GND", cathode="PACK_POS", lcsc="C438223", mfr="Shandong Jingdao", footprint="Diode_SMD:D_SMC")
    res("R39", "10m 1%", "PACK_NEG", "GND", pkg="2512")
    # Own line from R39.2 on the board: tapped from the ground plane, U7 also reads the plane's drop, 5 to 7 % of the shunt's
    res("R72", "0R", "GND", "SHUNT_SENSE_P")

    # U7 — INA228 on dedicated INTERNAL I2C0 (isolated from external 18P dock I2C1!)
    # INA228AIDGSR (SLYS021): INA228 pinout and address, 20-bit, 85 V bus input. It reads the pack drop during the
    # load pulse at HV_DIV_MID with ~0.4 mV resolution (the ESP32 ADC only sees 25 mV steps).
    u7 = make_part(
        "INA228AIDGSR",
        "U7",
        "INA228AIDGSR",
        "Package_SO:MSOP-10_3x3mm_P0.5mm",
        [
            ("1", "A1"),
            ("2", "A0"),
            ("3", "ALERT"),
            ("4", "SDA"),
            ("5", "SCL"),
            ("6", "VS"),
            ("7", "GND"),
            ("8", "VBUS"),
            ("9", "IN-"),
            ("10", "IN+"),
        ],
        mpn="INA228AIDGSR",
        lcsc="C2887910",
        mfr="Texas Instruments",
    )
    connect(
        u7,
        {
            "1": "GND",
            "2": "GND",
            "3": "INA_ALERT_N",
            "4": "I2C0_SDA",
            "5": "I2C0_SCL",
            "6": "P3V3_MAIN",
            "7": "GND",
            # Kelvin sense across R39: IN+ (10) = GND through R72, IN- (9) = PACK_NEG -> discharge current reads
            # POSITIVE (shunt current flows GND->PACK_NEG), charge/wake reads negative so the SOL alert
            # can kill the pulse. VBUS (8) sits on the pack divider tap: 38 V at 75 V pack, 85 V max.
            "8": "HV_DIV_MID",
            "9": "PACK_NEG",
            "10": "SHUNT_SENSE_P",
        },
    )
    cap("C15", "100nF", "P3V3_MAIN", "GND")
    res("R17", "4.7k", "I2C0_SDA", "P3V3_MAIN")
    res("R18", "4.7k", "I2C0_SCL", "P3V3_MAIN")
    res("R53", "10k", "INA_ALERT_N", "P3V3_MAIN")


@block("pack_sense")
def _pack_voltage_sense() -> None:
    # High-side switched 0-70 V Pack Voltage Sense Divider (150V P-FET SI2325DS >> 113V TVS clamp!)
    fet(
        "Q3",
        "SI2325DS",
        gate="Q_HVS_G",
        source="PACK_POS",
        drain="HV_DIV_TOP",
        lcsc="C60773",
        mpn="SI2325DS-T1-GE3",
        mfr="Vishay",
    )
    res("R31", "100k", "PACK_POS", "Q_HVS_G", pkg="1206")
    zener_12v("DZ2", anode="Q_HVS_G", cathode="PACK_POS")
    res("R32", "100k", "Q_HVS_G", "Q3_G_R", pkg="1206")
    npn_mmbt5551("Q4", base="Q4_B", emitter="GND", collector="Q3_G_R")
    res("R33", "10k", "HV_SENSE_EN", "Q4_B")
    res("R34", "10k", "HV_SENSE_EN", "GND")
    res("R54", "30k", "HV_DIV_TOP", "HV_DIV_MID")
    res("R61", "30k", "HV_DIV_MID", "ADC_PACK_V")
    res("R55", "2k", "ADC_PACK_V", "GND")
    cap("C16", "10nF", "ADC_PACK_V", "GND")
    clamp_bat54s("D6", "GND", "P3V3_MAIN", "ADC_PACK_V")


@block("pulse_timer")
def _pulse_timer() -> None:
    # U5 — TLC555IDR CMOS Rail-to-Rail (4.95V VOH) Hardware 5.2 ms Pulse-IR Safety Monostable!
    # Q13 (2N7002) level-shifts 3.3V PULSE_TRIG -> full 5V->0V edge across C19 so NE555_TRIG dips to ~0V (<< 1.67V)!
    u5 = make_part(
        "TLC555IDR",
        "U5",
        "TLC555IDR",
        "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
        [
            ("1", "GND"),
            ("2", "TRIG"),
            ("3", "OUT"),
            ("4", "RESET"),
            ("5", "CONT"),
            ("6", "THRES"),
            ("7", "DISCH"),
            ("8", "VCC"),
        ],
        mpn="TLC555IDR",
        lcsc="C6987",
        mfr="Texas Instruments",
    )
    connect(
        u5,
        {
            "1": "GND",
            "8": "P5V_MAIN",
            "4": "INA_ALERT_N",
            "2": "NE555_TRIG",
            "3": "NE555_OUT",
            "5": "NE555_CV",
            "6": "NE555_RC",
            "7": "NE555_RC",
        },
    )
    cap("C17", "100nF", "P5V_MAIN", "GND")
    cap("C18", "10nF", "NE555_CV", "GND")
    res("R48", "10k", "PULSE_TRIG", "GND")
    fet_2n7002("Q13", gate="PULSE_TRIG", source="GND", drain="TRIG_5V_INV")
    res("R62", "10k", "P5V_MAIN", "TRIG_5V_INV")
    res("R27", "100k", "P5V_MAIN", "NE555_TRIG")
    cap("C19", "10nF", "NE555_TRIG_SRC", "NE555_TRIG")
    clamp_bat54s("D7", "GND", "P5V_MAIN", "NE555_TRIG")
    # Hardware min repeat time (crashed-firmware protection): while NE555_OUT is high,
    # Q19 holds PULSE_BUSY_N discharged; it recharges through R_off 220k/C_off 1uF for
    # ~0.5 s AFTER the pulse ends (100k*10uF, recharge to Q18 Vth ~2.1 V), so Q18 blocks
    # any further TRIG dips for a minimum ~0.55 s period. Worst-case repeated-trigger
    # duty <= ~1% -> <0.2 W avg into the 8x SR2512 2W pulse bank (112 mJ/pulse), safe even
    # if the INA228 ALERT_N kill is unprogrammed and the MCU toggles PULSE_TRIG at max rate.
    fet_2n7002("Q18", gate="PULSE_BUSY_N", source="TRIG_5V_INV", drain="NE555_TRIG_SRC")
    fet_2n7002("Q19", gate="NE555_OUT", source="GND", drain="PULSE_BUSY_N")
    res("R67", "100k", "P5V_MAIN", "PULSE_BUSY_N")
    cap("C21", "10uF", "PULSE_BUSY_N", "GND")
    # R28 4.7k + C20 1uF -> t = 1.1*R*C = 5.17 ms hard cap (< 25 ms requirement); short enough
    # that 8x SR2512 2W anti-surge pulse resistors survive the single-pulse energy (see below).
    res("R28", "4.7k", "P5V_MAIN", "NE555_RC")
    cap("C20", "1uF", "NE555_RC", "GND")


@block("pulse_load")
def _pulse_load() -> None:
    # F3 fix: SUD15N15-95 only characterises RDS(on) at Vgs=6 V and Vth can reach 4 V,
    # leaving the 5 V TLC555 drive unproven at 2 A/70 V. AOD2544 (C485688) is a true
    # logic-level 150 V FET: 66 mohm @ Vgs=4.5 V rated, Vth <= 2.7 V, +/-20 V gate.
    q2 = make_part(
        "AOD2544",
        "Q2",
        "AOD2544",
        "Package_TO_SOT_SMD:TO-252-2",
        [("1", "G"), ("2", "D"), ("3", "S")],
        mpn="AOD2544",
        lcsc="C485688",
        mfr="Alpha & Omega",
    )
    connect(
        q2,
        {
            "1": "LOAD_GATE",
            "2": "LOAD_SW_NODE",
            "3": "GND",  # Source on GND: pulse current returns through R39 shunt -> INA228 sees it
        },
    )
    res("R29", "100R", "NE555_OUT", "LOAD_GATE")
    res("R30", "10k", "LOAD_GATE", "GND")
    # 8x parallel YAGEO SR2512JK-7W300RL (300R, 2W anti-surge, pulse-load rated, LCSC C20167104):
    # bank = 37.5R -> 2.0 A @75 V; per-resistor single pulse = 75^2/300 = 18.75 W for ~5.2 ms,
    # inside the SR-series Fig.7-3 2512 pulse-load curve (~50 W @5 ms) with >=1.5x margin.
    # Firmware MUST keep Paverage <= 2 W: >= 0.5 s pause between pulses (recommend >= 2 s).
    for rname in ("R35", "R36", "R37", "R38", "R68", "R69", "R70", "R71"):
        res(rname, "300R 2W SR", "PACK_POS", "LOAD_SW_NODE", pkg="2512")


@block("wake")
def _wake() -> None:
    # Safe CC Wake Stage (K1 switches <=24 V VIN_BUS -> Q5 -60V/6.2A AO4421 -> 300R 2W (1.7 W into a dead short at 24 V) -> US1M 1000V -> PACK_POS!)
    # KiCad 10 Relay_DPDT_Omron_G6K-2F-Y pad numbers: A1(COIL+), A2(COIL-), 11/12/14(COM1/NC1/NO1), 21/22/24(COM2/NC2/NO2)
    k1 = make_part(
        "G6K_2F_Y",
        "K1",
        "G6K-2F-Y-5V",
        "Relay_SMD:Relay_DPDT_Omron_G6K-2F-Y",
        [
            ("A1", "COIL+"),
            ("12", "NC1"),
            ("11", "COM1"),
            ("14", "NO1"),
            ("24", "NO2"),
            ("21", "COM2"),
            ("22", "NC2"),
            ("A2", "COIL-"),
        ],
        mpn="G6K-2F-Y-TR DC5",
        lcsc="C2982926",
        mfr="Omron",
    )
    connect(
        k1,
        {
            "A1": "P5V_MAIN",
            "A2": "K1_COIL_N",
            "11": "VIN_BUS",
            "14": "WAKE_K1_OUT",
            "21": "VIN_BUS",
            "24": "WAKE_K1_OUT",
        },
    )
    fet_2n7002("Q10", gate="RLY_K1_WAKE", source="GND", drain="K1_COIL_N")
    res("R46", "10k", "RLY_K1_WAKE", "GND")
    diode_1n4148w("D9", anode="K1_COIL_N", cathode="P5V_MAIN")

    diode("D8", "SS56", anode="WAKE_K1_OUT", cathode="WAKE_PRE", lcsc="C18199169", mfr="", footprint="Diode_SMD:D_SMA")
    pfet_ao4421("Q5", gate="Q_WAKE_G", source="WAKE_PRE", drain="WAKE_SW")
    res("R56", "100k", "WAKE_PRE", "Q_WAKE_G")
    zener_12v("DZ3", anode="Q_WAKE_G", cathode="WAKE_PRE")
    res("R57", "10k", "Q_WAKE_G", "Q5_G_R")
    npn_mmbt5551("Q12", base="Q12_B", emitter="GND", collector="Q5_G_R")
    res("R58", "10k", "WAKE_CC_EN", "Q12_B")
    res("R59", "10k", "WAKE_CC_EN", "GND")
    res("R60", "300R 2W SR", "WAKE_SW", "WAKE_DIODE_IN", pkg="2512")
    diode_us1m("D11", anode="WAKE_DIODE_IN", cathode="PACK_POS")


@block("console")
def _display() -> None:
    # COMPACT CONSOLE UI: 2.4" SPI IPS LCD (J4, GMT024-08-SPI8P 1:1 Pinout!), 1-PIN ADC1 3-BUTTON LADDER (SW1-3), 3x HIDDEN SK6805 RGB LEDs (LED1-3)
    j4 = make_part(
        "LCD_SPI_8P",
        "J4",
        "LCD_2.4IN_IPS_SPI",
        "Connector_PinHeader_2.54mm:PinHeader_1x08_P2.54mm_Vertical",
        [("1", "GND"), ("2", "VCC"), ("3", "SCL"), ("4", "SDA"), ("5", "RST"), ("6", "DC"), ("7", "CS"), ("8", "BL")],
        mpn="GMT024-08-SPI8P",
        assembly="hand",
        mfr="GoldenMorning/Generic",
    )
    connect(
        j4,
        {
            "1": "GND",
            "2": "P3V3_MAIN",
            "3": "SPI_SCK",
            "4": "SPI_MOSI",
            "5": "LCD_RST_N",
            "6": "LCD_DC",
            "7": "LCD_CS_N",
            "8": "LCD_BL_PWM",
        },
    )
    res("R45", "10k", "LCD_CS_N", "P3V3_MAIN")


@block("buttons")
def _buttons() -> None:
    # 1-Pin ADC1 Multi-Button Resistor Ladder (10k PU + 100nF + SW1=2.2k / SW2=6.8k / SW3=22k)
    res("R40", "10k", "P3V3_MAIN", "BTN_ADC")
    cap("C22", "100nF", "BTN_ADC", "GND")
    for sw_ref, r_ref, r_val in (("SW1", "R41", "2.2k"), ("SW2", "R42", "6.8k"), ("SW3", "R43", "22k")):
        sw = make_part(
            "TS_1187A",
            sw_ref,
            "TS-1187A",
            "Button_Switch_SMD:SW_Push_1P1T_XKB_TS-1187A",
            [("1", "A"), ("2", "B")],
            mpn="TS-1187A-B-A-B",
            lcsc="C318884",
            mfr="XKB",
        )
        sw_node = f"{sw_ref}_R"
        connect(
            sw,
            {
                "1": "BTN_ADC",
                "2": sw_node,
            },
        )
        res(r_ref, r_val, sw_node, "GND")


@block("leds")
def _leds() -> None:
    # 3x Tightly Grouped Hidden-Under-Plastic SK6805-EC20 RGB LEDs (6.0 mm pitch!)
    res("R44", "330R", "LED_RGB_DIN", "LED1_DIN")
    led_in = "LED1_DIN"
    for idx in (1, 2, 3):
        led = make_part(
            "SK6805_EC20",
            f"LED{idx}",
            "SK6805-EC20",
            "cellbridge:LED_SK6805-EC20_2.0x2.0mm",
            [("1", "VDD"), ("2", "DOUT"), ("3", "GND"), ("4", "DIN")],
            mpn="SK6805-EC20",
            lcsc="C2890036",
            mfr="OPSCO",
        )
        connect(
            led,
            {
                "1": "P5V_MAIN",
                "3": "GND",
                "4": led_in,
            },
        )
        led_out = f"LED{idx}_DOUT"
        connect(
            led,
            {
                "2": led_out,
            },
        )
        cap(f"C{29 + idx}", "100nF", "P5V_MAIN", "GND")
        led_in = led_out


@block("misc")
def _mounting_holes() -> None:
    # 4x M3 Grounded Mechanical Mounting Holes (78.0 x 46.0 mm pitch)
    for i in range(1, 5):
        mh = make_part(
            "MH_M3",
            f"MH{i}",
            "M3_NPTH",
            "MountingHole:MountingHole_3.2mm_M3_Pad_Via",
            [("1", "GND")],
            mpn="M3_HOLE",
            assembly="none",
            mfr="Mechanical",
        )
        connect(
            mh,
            {
                "1": "GND",
            },
        )


def build() -> None:
    _mcu()
    _barrel_input()
    _usb_supply_switch()
    _input_voltage_sense()
    _buck_5v()
    _buck_3v3()
    _usb()
    _snapshot_vault()
    _adapter_dock()
    _adapter_supply_12_24v()
    _adapter_supply_3v3()
    _pack_front_end()
    _pack_voltage_sense()
    _pulse_timer()
    _pulse_load()
    _wake()
    _display()
    _buttons()
    _leds()
    _mounting_holes()


NET_CLASSES = {
    "PACK": ["PACK_POS_RAW", "PACK_POS", "PACK_NEG", "WAKE_DIODE_IN", "LOAD_SW_NODE", "HV_DIV_TOP"],
    "INPUT": ["VIN_RAW", "VIN_FUSED", "VIN_EXT", "VIN_BUS", "ADAPT_VBUS_OUT"],
}
