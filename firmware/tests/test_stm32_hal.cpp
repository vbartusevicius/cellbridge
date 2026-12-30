// Runs the adapter's chip code (target/stm32g031/hal_stm32.cpp) on the host. The register blocks are ordinary memory at
// the chip's own addresses, with a thread that answers the ready flags. Expected values: RM0444 Rev6, DS12992.
#include "../adapter/AdapterCore.hpp"
#include "../adapter/Brands.hpp"
#include "../adapter/I2cMailbox.hpp"
#include "../target/stm32g031/hal_stm32.h"
#include "stm32g031xx.h"

#include <sys/mman.h>

#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <thread>
#include <vector>

extern "C" void I2c1_Irq();
extern "C" void Tim2_Irq();

namespace {

using namespace cellbridge::adapter;

int failures = 0;
#define CHECK(cond) do { if (!(cond)) { std::printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #cond); ++failures; } } while (0)

void mapRegisters(uintptr_t base, std::size_t size) {
    void* const at = reinterpret_cast<void*>(base);
    if (mmap(at, size, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED_NOREPLACE, -1, 0) != at) {
        std::perror("mmap of the register block");
        std::exit(1);
    }
}

uint32_t reg(uintptr_t address) { return *reinterpret_cast<volatile uint32_t*>(address); }

// Clears ADCAL and raises the ready flags, as the converter does.
class AdcHardware {
public:
    AdcHardware() : worker_([this] {
        while (!stop_) {
            if ((ADC1->CR & ADC_CR_ADCAL) != 0U) {
                calibrated_with_regulator = (ADC1->CR & ADC_CR_ADVREGEN) != 0U;
                ADC1->CR = ADC1->CR & ~ADC_CR_ADCAL;
            }
            ADC1->ISR = ADC_ISR_ADRDY | ADC_ISR_EOC | ADC_ISR_CCRDY;
            std::this_thread::yield();
        }
    }) {}
    ~AdcHardware() { stop_ = true; worker_.join(); }
    std::atomic<bool> calibrated_with_regulator{false};

private:
    std::atomic<bool> stop_{false};
    std::thread worker_;
};

void testDockPinsAndTiming() {
    i2cInit(0x60);
    CHECK((reg(0x50000420) >> 24U) == 0x66U);            // GPIOB_AFRL: PB6, PB7 = AF6 = I2C1
    CHECK(((reg(0x50000400) >> 12U) & 0xFU) == 0xAU);    // GPIOB_MODER: alternate function
    CHECK((reg(0x50000404) & 0xC0U) == 0xC0U);           // GPIOB_OTYPER: open drain
    CHECK(reg(0x40005410) == 0x30420F13U);               // I2C1_TIMINGR, table 173, 100 kHz
    CHECK(reg(0x40005408) == (0x8000U | (0x60U << 1U))); // I2C1_OAR1
}

void testTickRunsPastTheTimerRange() {
    tim2Init();
    const uint32_t start = g_ms;
    for (int i = 0; i < 1000; ++i) {
        TIM2->SR = TIM_SR_CC1IF;
        Tim2_Irq();
        CHECK(TIM2->CCR1 <= TIM2->ARR);
    }
    CHECK(g_ms - start == 1000U);
}

void testAdcReadsMillivolts() {
    AdcHardware hardware;
    adcInit();
    CHECK(hardware.calibrated_with_regulator);
    CHECK((ADC1->CR & ADC_CR_ADEN) != 0U);
    *reinterpret_cast<volatile uint32_t*>(0x40012440) = 2048U;  // ADC_DR
    CHECK(adcReadMv(15) == 1650U);
    CHECK(reg(0x40012428) == (1U << 15U));                      // ADC_CHSELR
}

void testOutputsCanBeSwitchedOff() {
    static constexpr apins::GpioRef bleed[] = {apins::P11};
    constexpr apins::GpioRef none{0xFF, 0, 0xFF};
    Stm32AdapterHal hal(kBrands[0], nullptr, 0, none, none, none, none, bleed, 1, none);
    GPIOA->BRR = 0;
    GPIOC->MODER = 0xFFFFFFFFU;
    hal.init();
    CHECK(reg(0x50000028) == (1U << 4U));                       // GPIOA_BRR: PA4 low
    CHECK(((reg(0x50000800) >> 30U) & 3U) == 1U);               // GPIOC_MODER: ADAPT_INT_N is an output
    hal.raiseFaultIrq();
    CHECK(reg(0x50000828) == (1U << 15U));
}

void testDataLineIsReleasedAtStart() {
    constexpr apins::GpioRef none{0xFF, 0, 0xFF};
    Stm32AdapterHal hal(kBrands[0], nullptr, 0, none, none, none, none, nullptr, 0, apins::P9);
    GPIOA->BRR = 0;
    GPIOA->MODER = 0xFFFFFFFFU;
    hal.init();
    CHECK(reg(0x50000028) == (1U << 2U));                       // GPIOA_BRR: PA2 low
    CHECK(((reg(0x50000000) >> 4U) & 3U) == 1U);                // GPIOA_MODER: PA2 is an output
}

class QuietHal final : public IAdapterHal {
public:
    uint8_t bleed{0};
    uint16_t readCellTapMv(uint8_t) override { return 0; }
    int16_t readTempDeciC() override { return 250; }
    bool interlockClosed() override { return true; }
    void setBoostEnable(bool) override {}
    void setBleedMask(uint8_t mask) override { bleed = mask; }
    void raiseFaultIrq() override {}
    void allOutputsOff() override { bleed = 0; }
    uint32_t millis() const override { return 0; }
};

class Dock {
public:
    void address(bool read) { fire(I2C_ISR_ADDR | (read ? I2C_ISR_DIR : 0U)); }
    void send(uint8_t byte) { I2C1->RXDR = byte; fire(I2C_ISR_RXNE); }
    // The last byte and the next event arrive before the interrupt ran.
    void sendThen(uint8_t byte, uint32_t event) { I2C1->RXDR = byte; fire(I2C_ISR_RXNE | event); }
    uint8_t receive() { fire(I2C_ISR_TXIS); return static_cast<uint8_t>(I2C1->TXDR); }
    void stop() { fire(I2C_ISR_STOPF); }

private:
    static void fire(uint32_t flags) { I2C1->ISR = flags; I2c1_Irq(); }
};

void testBaseReadsIdentityWithRepeatedStart() {
    QuietHal hal;
    for (const auto& brand_config : kBrands) {
        AdapterCore core(brand_config, hal);
        I2cMailbox mailbox(core);
        g_mailbox = &mailbox;
        Dock dock;
        for (const bool late_interrupt : {false, true}) {
            dock.address(false);
            if (late_interrupt) {
                dock.sendThen(cellbridge::adapter::reg::kIdentity, I2C_ISR_ADDR | I2C_ISR_DIR);
            } else {
                dock.send(cellbridge::adapter::reg::kIdentity);
                dock.address(true);                             // no STOP in between
            }
            uint8_t answer[11];
            for (auto& byte : answer) { byte = dock.receive(); }
            dock.stop();
            CHECK(answer[0] == brand_config.brand_code);
            CHECK(crc8(answer, 10) == answer[10]);
        }
    }
    g_mailbox = nullptr;
}

void testBaseWritesACommand() {
    QuietHal hal;
    AdapterCore core(*findBrand(brand::kDewaltFlexVolt), hal);
    I2cMailbox mailbox(core);
    g_mailbox = &mailbox;
    Dock dock;
    std::vector<uint8_t> frame{cellbridge::adapter::reg::kBalanceMask, 0x05U};
    frame.push_back(crc8(frame.data(), frame.size()));
    dock.address(false);
    for (const uint8_t byte : frame) { dock.send(byte); }
    CHECK(hal.bleed == 0U);
    dock.stop();
    CHECK(hal.bleed == 0x05U);
    dock.address(false);                                        // far too long: ignored as a whole
    for (int i = 0; i < 100; ++i) { dock.send(0x22U); }
    dock.stop();
    CHECK(hal.bleed == 0x05U && core.crcErrors() == 0U);
    g_mailbox = nullptr;
}

}  // namespace

int main() {
    mapRegisters(0x40000000U, 0x30000U);  // APB, AHB
    mapRegisters(0x50000000U, 0x2000U);   // GPIO
    mapRegisters(0xE000E000U, 0x1000U);   // NVIC
    testDockPinsAndTiming();
    testTickRunsPastTheTimerRange();
    testAdcReadsMillivolts();
    testOutputsCanBeSwitchedOff();
    testDataLineIsReleasedAtStart();
    testBaseReadsIdentityWithRepeatedStart();
    testBaseWritesACommand();
    if (failures == 0) { std::printf("test_stm32_hal: ALL PASS\n"); }
    return failures == 0 ? 0 : 1;
}
