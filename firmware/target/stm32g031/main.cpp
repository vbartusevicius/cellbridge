// Adapter cartridge firmware — one source tree, per-brand build:
//   arm-none-eabi-g++ -DADAPTER_BRAND=<idx>  (0=makita 1=milwaukee 2=hikoki
//   3=dewalt 4=dyson — index into kBrands[] in firmware/adapter/Brands.hpp)
// Boot order (task requirement): EVERY power output off before anything else;
// independent IWDG armed last; all outputs also off on I2C silence >500 ms and
// on any CRC error (enforced inside AdapterCore).
#include "hal_stm32.h"
#include "stm32g031xx.h"
#include "../../adapter/Brands.hpp"

#ifndef ADAPTER_BRAND
#define ADAPTER_BRAND 0
#endif

using namespace cellbridge::adapter;

namespace {

constexpr std::size_t kBrandIdx = ADAPTER_BRAND;
static_assert(kBrandIdx < kBrandCount, "ADAPTER_BRAND index out of range");

// --- per-brand pad wiring (verified vs hardware/layout/revb/adapter_*/*.kicad_pcb
//     U1 pads by scripts/check_adapter_pads.py; pad10 = PA3 is pull-up-only
//     everywhere, see pins.h) ---
constexpr apins::GpioRef kTapsDewalt[]  = {apins::P7, apins::P8, apins::P9, apins::P18};    // ADC_C1..4 (C4=PA13/IN17)
constexpr apins::GpioRef kBleedDewalt[] = {apins::P11, apins::P12, apins::P13, apins::P14}; // BLD_1..4
constexpr apins::GpioRef kTapsDyson[]   = {apins::P9, apins::P14, apins::P11, apins::P12, apins::P13}; // C1,C2(pad14),C3..C5

struct BrandIo {
    const apins::GpioRef* taps;  uint8_t tap_count;
    const apins::GpioRef* bleed; uint8_t bleed_count;
    apins::GpioRef th_ntc;
    apins::GpioRef interlock;
    apins::GpioRef boost_en;
    apins::GpioRef vin_sns;
    apins::GpioRef tx_gate;      // transistor that pulls the pack's data line low
};
constexpr apins::GpioRef kUnused{0xFF, 0, 0xFF};

constexpr BrandIo kIo[] = {
    /*makita*/    {nullptr,     0, nullptr,     0, apins::P7 /*MAK_TH_MCU*/,    kUnused, kUnused, kUnused, apins::P9 /*MAK_1W_TX*/},
    /*milwaukee*/ {nullptr,     0, nullptr,     0, apins::P7 /*MIL_TH_ID*/, kUnused, kUnused, kUnused, kUnused},
    /*hikoki*/    {nullptr,     0, nullptr,     0, apins::P7 /*HIK_T_NTC*/, kUnused,
                   apins::P11 /*BST_EN on pad11=PA4*/, kUnused, kUnused},
    /*dewalt*/    {kTapsDewalt, 4, kBleedDewalt, 4, apins::P16 /*DW_TH*/,
                   apins::P15 /*DW_FV_SW*/,
                   apins::P2 /*BST_EN on pad2=PC14*/, kUnused, kUnused},
    /*dyson*/     {kTapsDyson,  5, nullptr,     0, apins::P7 /*DYS_TH*/,    kUnused, kUnused, kUnused, kUnused},
};

constexpr uint32_t kWatchdogStart = 0xCCCCU, kWatchdogUnlock = 0x5555U, kWatchdogFeed = 0xAAAAU;

void iwdgArm() {
    IWDG->KR = kWatchdogStart;
    IWDG->KR = kWatchdogUnlock;
    IWDG->PR = 4U;              // /64
    IWDG->RLR = 800U;           // ~1.6 s @ 32 kHz LSI
    while ((IWDG->SR & (IWDG_SR_PVU | IWDG_SR_RVU)) != 0U) { }
    IWDG->KR = kWatchdogFeed;
}

}  // namespace

extern "C" void app_main();

extern "C" void app_main() {
    // 1. Clocks on, all GPIOs still inputs (reset default = all outputs off).
    RCC->IOPENR = RCC_IOPENR_GPIOAEN | RCC_IOPENR_GPIOBEN | RCC_IOPENR_GPIOCEN | RCC_IOPENR_GPIOFEN;

    const BrandIo& io = kIo[kBrandIdx];
    const BrandConfig& cfg = kBrands[kBrandIdx];

    // 2. HAL init drives every power output LOW before MODER enable.
    static Stm32AdapterHal hal(cfg, io.taps, io.tap_count, io.th_ntc,
                               io.interlock, io.boost_en, io.vin_sns,
                               io.bleed, io.bleed_count, io.tx_gate);
    hal.init();

    // 3. Peripherals + shared register protocol core.
    adcInit();
    tim2Init();
    static AdapterCore core(cfg, hal);
    static I2cMailbox mailbox(core);
    g_mailbox = &mailbox;
    i2cInit(0x60);
    hal.lateAnalogInit();          // PA13/SWDIO analog AFTER start-up (DeWalt
                                   // C4; SWD lost on DeWalt — recover via ROM
                                   // I2C bootloader, see firmware/README.md)

    // 4. Independent watchdog armed last — any boot fault already left
    //    every output in the safe state.
    iwdgArm();

    for (;;) {
        __disable_irq();              // the mailbox changes the core from the I2C interrupt
        const bool healthy = core.tick();
        __enable_irq();
        if (healthy) {
            IWDG->KR = kWatchdogFeed; // feed only while core is healthy:
        }                             // fault/silence -> watchdog reset
        __WFI();
    }
}
