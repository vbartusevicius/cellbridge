// Adapter cartridge firmware — one source tree, per-brand build:
//   arm-none-eabi-g++ -DADAPTER_BRAND=<idx>  (0=makita 1=milwaukee 2=hikoki
//   3=dewalt 4=xgt — index into kBrands[] in firmware/adapter/Brands.hpp)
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

// --- per-brand pad wiring (scripts/check_adapter_pads.py compares it with the boards; pad10 = PA3 is
//     pull-up-only everywhere, see pins.h) ---
constexpr apins::GpioRef kTapsDewalt[]  = {apins::P7, apins::P8, apins::P9, apins::P15};    // ADC_C1..4
constexpr apins::GpioRef kBleedDewalt[] = {apins::P11, apins::P12, apins::P13, apins::P14}; // BLD_1..4
constexpr apins::GpioRef kDriversMakita[]    = {apins::P9, apins::P12};  // MAK_1W_TX, MAK_CHG_EN_MCU
constexpr apins::GpioRef kDriversMilwaukee[] = {apins::P9};              // MIL_TXD
constexpr apins::GpioRef kDriversHikoki[]    = {apins::P9, apins::P11};  // HIK_V_TX, HIK_LS_TX, high = contact low
constexpr apins::GpioRef kWatchedHikoki[]    = {apins::P7, apins::P8, apins::P12, apins::P13};  // LD, T, V, LS
constexpr apins::GpioRef kDriversXgt[]       = {apins::P9};              // XGT_TR_TX, high = 5 V on TR

constexpr BrandIo kIo[] = {
    /*makita*/    {nullptr, 0, nullptr, 0, kDriversMakita, 2, apins::P7 /*MAK_TH_MCU*/, kUnused,
                   apins::P8 /*MAK_1W_RX*/, apins::P9, apins::P12},
    /*milwaukee*/ {nullptr, 0, nullptr, 0, kDriversMilwaukee, 1, kUnused, kUnused, kUnused, kUnused, kUnused,
                   apins::P8 /*MIL_RXD*/, apins::P9, kUnused, false},
    /*hikoki*/    {nullptr, 0, nullptr, 0, kDriversHikoki, 2, kUnused, kUnused, kUnused, kUnused, kUnused,
                   apins::P8 /*HIK_T_RX*/, apins::P9, apins::P11, true, kWatchedHikoki, 4},
    /*dewalt*/    {kTapsDewalt, 4, kBleedDewalt, 4, nullptr, 0, apins::P16 /*DW_TH_SNS*/, apins::P17 /*DW_BP_SNS*/},
    /*xgt*/       {nullptr, 0, nullptr, 0, kDriversXgt, 1, kUnused, kUnused, kUnused, kUnused, kUnused,
                   apins::P8 /*XGT_TR_RX*/, apins::P9, kUnused, true},
};
static_assert(sizeof(kIo) / sizeof(kIo[0]) == kBrandCount);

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

    const BrandConfig& cfg = kBrands[kBrandIdx];

    // 2. HAL init drives every power output LOW before MODER enable.
    static Stm32AdapterHal hal(kIo[kBrandIdx]);
    hal.init();

    // 3. Peripherals + shared register protocol core.
    adcInit();
    tim2Init();
    static AdapterCore core(cfg, hal);
    static I2cMailbox mailbox(core);
    g_mailbox = &mailbox;
    i2cInit(0x60);

    // 4. Independent watchdog armed last — any boot fault already left
    //    every output in the safe state.
    iwdgArm();

    for (;;) {
        // The mailbox changes the core from the I2C interrupt. The timer stays on: it sends and receives bits.
        NVIC_DisableIRQ(I2C1_IRQn);
        const bool healthy = core.tick();
        const bool exchange_due = core.beginPackExchange();
        NVIC_EnableIRQ(I2C1_IRQn);
        if (exchange_due) {
            const bool answered = core.runPackExchange();
            NVIC_DisableIRQ(I2C1_IRQn);
            core.finishPackExchange(answered);
            NVIC_EnableIRQ(I2C1_IRQn);
        }
        if (healthy) {
            IWDG->KR = kWatchdogFeed; // feed only while core is healthy:
        }                             // fault/silence -> watchdog reset
        __WFI();
    }
}
