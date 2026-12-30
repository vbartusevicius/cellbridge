#pragma once
// TSSOP-20 pad -> STM32G031F8P6 port/pin (DS12992 Table 12, verified against
// hardware/releases/evt-reva/adapter_*/*.kicad_pcb U1 pad nets via pads.py):
//   pad1=PB7(I2C1_SDA) pad2=PC14 pad3=PC15(INT_N) pad4=VDD pad5=VSS
//   pad6=PF2-NRST pad7..14=PA0..PA7 pad15=PA8 pad16=PA11 pad17=PA12
//   pad18=PA13 pad19=PA14-BOOT0 pad20=PB6(I2C1_SCL)
// ADC channels: PA0..PA7 = ADC_IN0..7; PA11 = ADC_IN15; PA12 = ADC_IN16;
// PA13 = ADC_IN17 (DS12992 Table 12 additional function).
#include <cstdint>

namespace apins {

struct GpioRef {
    uint8_t port;   // 0=A 1=B 2=C
    uint8_t pin;
    uint8_t adc_ch; // 0xFF = not analog
};

constexpr GpioRef P1  {1, 7,  0xFF};  // PB7  I2C1_SDA (dock)
constexpr GpioRef P2  {2, 14, 0xFF};  // PC14  (DeWalt BST_EN)
constexpr GpioRef P3  {2, 15, 0xFF};  // PC15  (ADAPT_INT_N, open-drain low when idle)
constexpr GpioRef P7  {0, 0,  0};     // PA0  ADC_IN0
constexpr GpioRef P8  {0, 1,  1};     // PA1  ADC_IN1
constexpr GpioRef P9  {0, 2,  2};     // PA2  ADC_IN2 / USART2_TX
constexpr GpioRef P10 {0, 3,  3};     // PA3  ADC_IN3 / USART2_RX — PULL-UP ONLY
// PA3 (AN2606 p.258, BL V5.2): PA3 LOW during BOOT0 entry wedges the ROM
// loader in USART2 detection — I2C 0x56 never ACKs. Final boards hold PA3
// >=0.7 VDD via a pull-up on every adapter and use pad 10 for NOTHING else
// (Makita's MAK_SPU_EN net sits here but is only a pulled-up PFET gate —
// firmware must never drive PA3 low). Milwaukee RX moved to PA1, DeWalt
// ADC_C4 to PA13/IN17, Dyson DYS_C2_SNS to PA7/IN7.
constexpr GpioRef P11 {0, 4,  4};     // PA4  ADC_IN4
constexpr GpioRef P12 {0, 5,  5};     // PA5  ADC_IN5
constexpr GpioRef P13 {0, 6,  6};     // PA6  ADC_IN6
constexpr GpioRef P14 {0, 7,  7};     // PA7  ADC_IN7
constexpr GpioRef P15 {0, 8,  0xFF};  // PA8  (DeWalt DW_FV_SW interlock input)
constexpr GpioRef P16 {0, 11, 15};    // PA11 ADC_IN15 (DW_TH)
constexpr GpioRef P17 {0, 12, 16};    // PA12 ADC_IN16 (DW_ID)
constexpr GpioRef P19 {0, 14, 0xFF};  // PA14 BOOT0/SWCLK
constexpr GpioRef P18 {0, 13, 17};    // PA13 ADC_IN17 — SWDIO on other brands;
// DeWalt consumes it as ADC_C4: configure analog ONLY after start-up so SWD
// stays attachable early in boot; with no SWD on DeWalt, field recovery is
// through the ROM I2C bootloader (BOOT0+NRST) — see firmware/README.md.
constexpr GpioRef P20 {1, 6,  0xFF};  // PB6  I2C1_SCL (dock)
// pad19 PA14-BOOT0, pad20 PB6 SCL, pad1 PB7 SDA — reserved, never touched.

}  // namespace apins

// ---- Per-brand pad usage (verified vs hardware/layout/revb/adapter_*/*.kicad_pcb
//      U1 pads by scripts/check_adapter_pads.py) ----
// makita:   7=MAK_TH_MCU 8=MAK_1W_RX 9=MAK_1W_TX 10=MAK_SPU_EN(PA3 pull-up only)
//           11=MAK_STAR_MCU 12=MAK_CHG_EN_MCU
// milwaukee:7=MIL_TH_ID 8=MIL_RXD(PA1 — NO UART-RX AF in silicon; TIM2_CH2
//           input-capture software UART) 9=MIL_TXD(PA2/USART2_TX)
//           10=PA3_PU 11=MIL_SLP_N 12=MIL_J1_WAKE
// hikoki:   7=HIK_T_NTC 9=HIK_LD_DATA_MCU 10=PA3_PU 11=BST_EN
// dewalt:   2=BST_EN(PC14) 7=ADC_C1 8=ADC_C2 9=ADC_C3 10=PA3_PU
//           11..14=BLD_1..4 15=DW_FV_SW 16=DW_TH 17=DW_ID 18=ADC_C4(PA13/IN17)
// dyson:    7=DYS_TH 8=DYS_DATA_MCU 9=DYS_C1_SNS 10=PA3_PU 11=DYS_C3_SNS
//           12=DYS_C4_SNS 13=DYS_C5_SNS 14=DYS_C2_SNS(PA7/IN7)
