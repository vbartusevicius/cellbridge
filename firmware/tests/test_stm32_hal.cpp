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

uint32_t pinMode(const GPIO_TypeDef* port, uint32_t pin) { return (port->MODER >> (pin * 2U)) & 3U; }
constexpr uint32_t kOutput = 1U, kAlternate = 2U, kAnalog = 3U;

void testOutputsCanBeSwitchedOff() {
    static constexpr apins::GpioRef bleed[] = {apins::P11};
    BrandIo io;
    io.bleed = bleed;
    io.bleed_count = 1;
    Stm32AdapterHal hal(io);
    GPIOA->BRR = 0;
    GPIOC->MODER = 0xFFFFFFFFU;
    hal.init();
    CHECK(reg(0x50000028) == (1U << 4U));                       // GPIOA_BRR: PA4 low
    CHECK(((reg(0x50000800) >> 30U) & 3U) == 1U);               // GPIOC_MODER: ADAPT_INT_N is an output
    hal.raiseFaultIrq();
    CHECK(reg(0x50000828) == (1U << 15U));
}

// Makita, Milwaukee and HiKOKI: PA2 is a transistor on a data contact; HiKOKI has a second one on PA4.
void testDataLinesAreReleasedAtStart() {
    static constexpr apins::GpioRef drivers[] = {apins::P11, apins::P9};
    BrandIo io;
    io.drivers = drivers;
    io.driver_count = 2;
    Stm32AdapterHal hal(io);
    GPIOA->BRR = 0;
    GPIOA->BSRR = 0;
    GPIOA->MODER = 0xFFFFFFFFU;
    hal.init();
    CHECK(GPIOA->BRR == (1U << 2U));                            // the last one written: PA2 low
    CHECK(pinMode(GPIOA, 2U) == kOutput && pinMode(GPIOA, 4U) == kOutput);
    CHECK(GPIOA->BSRR == 0U);                                   // nothing was ever set high
}

// The serial brands as main.cpp wires them.
BrandIo milwaukeeIo() {
    static constexpr apins::GpioRef drivers[] = {apins::P9};
    BrandIo io;
    io.drivers = drivers;
    io.driver_count = 1;
    io.serial_rx = apins::P8;
    io.serial_tx = apins::P9;
    return io;
}
BrandIo hikokiIo() {
    static constexpr apins::GpioRef drivers[] = {apins::P9, apins::P11};
    static constexpr apins::GpioRef watched[] = {apins::P7, apins::P8, apins::P12, apins::P13};
    BrandIo io;
    io.drivers = drivers;
    io.driver_count = 2;
    io.serial_rx = apins::P8;
    io.serial_tx = apins::P9;
    io.serial_tx_n = apins::P11;
    io.serial_inverted = true;
    io.watched = watched;
    io.watched_count = 4;
    return io;
}

constexpr SerialFormat k4800Msb{208U, 2U, false, true}, k9600{104U, 1U, false, false};

// What the last write to BSRR (set) or BRR (reset) left on a pin of port A.
bool wentHigh(uint32_t pin) { return GPIOA->BSRR == (1U << pin); }
bool wentLow(uint32_t pin) { return GPIOA->BRR == (1U << pin); }
void forgetPins() { GPIOA->BSRR = 0U; GPIOA->BRR = 0U; }

// A Milwaukee pack counts J2 held high as a charge.
void testMilwaukeeLineIsLowWhenClosed() {
    Stm32AdapterHal hal(milwaukeeIo());
    hal.init();
    CHECK(pinMode(GPIOA, 2U) == kOutput && wentLow(2U));
    ISerialPort& port = *hal.serialPort();
    forgetPins();
    CHECK(port.open(k4800Msb) && wentHigh(2U) && GPIOA->BRR == 0U);
    CHECK(pinMode(GPIOA, 1U) == kAlternate && ((GPIOA->AFR[0] >> 4U) & 0xFU) == 2U);  // PA1 = TIM2_CH2
    CHECK((TIM2->DIER & TIM_DIER_CC2IE) != 0U && (TIM2->CCER & 0xF0U) == 0xB0U);      // both edges
    forgetPins();
    hal.allOutputsOff();
    CHECK(wentLow(2U) && GPIOA->BSRR == 0U);
    CHECK((TIM2->DIER & (TIM_DIER_CC2IE | TIM_DIER_CC3IE)) == 0U);
}

void fireTimer(uint32_t flag) { TIM2->SR = flag; Tim2_Irq(); }

void testBitsGoOutAndComeIn() {
    Stm32AdapterHal hal(milwaukeeIo());
    hal.init();
    ISerialPort& port = *hal.serialPort();
    CHECK(port.open(k4800Msb));
    TIM2->CNT = 0xFFF0U;
    const uint8_t sync = 0xAAU;
    port.send(&sync, 1U);
    CHECK(TIM2->CCR3 == ((0xFFF0U + 208U) & 0xFFFFU) && (TIM2->DIER & TIM_DIER_CC3IE) != 0U);
    // start bit, 10101010 with the highest bit first, two stop bits
    for (const bool high : {false, true, false, true, false, true, false, true, false, true, true}) {
        const uint32_t due = TIM2->CCR3;
        forgetPins();
        fireTimer(TIM_SR_CC3IF);
        CHECK(high ? wentHigh(2U) : wentLow(2U));
        CHECK(TIM2->CCR3 == ((due + 208U) & 0xFFFFU) && port.uart().sending());
    }
    fireTimer(TIM_SR_CC3IF);
    CHECK(!port.uart().sending() && (TIM2->DIER & TIM_DIER_CC3IE) == 0U);

    // The pack answers 0xAA: an edge at every bit. The last one has none after it, so the tick ends the byte.
    uint32_t at = 0xFE00U;
    bool level = false;
    for (int bit = 0; bit < 10; ++bit, at += 208U, level = !level) {
        GPIOA->IDR = level ? 1U << 1U : 0U;
        TIM2->CCR2 = at & 0xFFFFU;
        fireTimer(TIM_SR_CC2IF);
    }
    TIM2->CNT = at & 0xFFFFU;
    fireTimer(TIM_SR_CC1IF);
    CHECK(port.uart().received() == 1U && port.uart().reply()[0] == 0xAAU && !port.uart().disturbed());
    hal.allOutputsOff();
}

// LS low and V high when idle: PA4 high turns the transistor on LS on, PA2 low leaves the one on V off.
void testHikokiPairAndForeignVoltage() {
    AdcHardware hardware;
    Stm32AdapterHal hal(hikokiIo());
    hal.init();
    ISerialPort& port = *hal.serialPort();
    ADC1->DR = 4095U;                                           // more than 3.3 V on a contact
    forgetPins();
    CHECK(!port.open(k9600) && GPIOA->BSRR == 0U);
    ADC1->DR = 4091U;                                           // the board's own pull-ups: up to 3.297 V
    CHECK(port.open(k9600) && wentHigh(4U) && wentLow(2U));
    const uint8_t byte = 0x01U;
    port.send(&byte, 1U);
    forgetPins();
    fireTimer(TIM_SR_CC3IF);                                    // start bit
    CHECK(wentHigh(2U) && wentLow(4U));
    forgetPins();
    fireTimer(TIM_SR_CC3IF);                                    // bit 0 = 1
    CHECK(wentHigh(4U) && wentLow(2U));
    forgetPins();
    hal.allOutputsOff();
    CHECK(GPIOA->BSRR == 0U && GPIOA->BRR == (1U << 4U));
}

void testOnlySerialBrandsHaveAPort() {
    Stm32AdapterHal hal(BrandIo{});
    CHECK(hal.serialPort() == nullptr);
}

// Counts microseconds as fast as it can.
class RunningTimer {
public:
    RunningTimer() : worker_([this] {
        while (!stop_) { TIM2->CNT = (TIM2->CNT + 1U) & 0xFFFFU; }
    }) {}
    ~RunningTimer() { stop_ = true; worker_.join(); }

private:
    std::atomic<bool> stop_{false};
    std::thread worker_;
};

void testMakitaPadsAndSilentLine() {
    static constexpr apins::GpioRef drivers[] = {apins::P9, apins::P12};
    BrandIo io;
    io.drivers = drivers;
    io.driver_count = 2;
    io.one_wire_rx = apins::P8;
    io.one_wire_tx = apins::P9;
    io.one_wire_enable = apins::P12;
    Stm32AdapterHal hal(io);
    GPIOA->MODER = 0xFFFFFFFFU;
    hal.init();
    CHECK(pinMode(GPIOA, 1U) == 0U);                            // PA1 input: it starts in analog mode and would read 0
    CHECK(pinMode(GPIOA, 2U) == kOutput && pinMode(GPIOA, 5U) == kOutput);
    hal.setOneWireEnable(true);
    CHECK(GPIOA->BSRR == (1U << 5U));                           // enable contact high
    hal.setOneWireEnable(false);
    CHECK(GPIOA->BRR == (1U << 5U));

    const RunningTimer timer;
    const uint8_t command[] = {0xCCU, 0xAAU, 0x00U};
    uint8_t reply[2]{};
    GPIOA->BSRR = 0U;
    GPIOA->IDR = 0U;                                            // a shorted line is never driven
    CHECK(!hal.exchangeOneWire(command, sizeof(command), reply, sizeof(reply)));
    CHECK(GPIOA->BSRR == 0U);
    GPIOA->IDR = 1U << 1U;                                      // nobody answers the reset
    CHECK(!hal.exchangeOneWire(command, sizeof(command), reply, sizeof(reply)));
    CHECK(GPIOA->BSRR == (1U << 2U) && GPIOA->BRR == (1U << 2U));  // pulled low once, then released
}

// Without a thermistor pad the converter must not be started: with no channel selected it never finishes.
void testAbsentThermistorIsNotMeasured() {
    ADC1->CR = 0;
    Stm32AdapterHal hal(BrandIo{});
    CHECK(hal.readTemperature().state == TempState::kAbsent);
    CHECK(ADC1->CR == 0U);
}

void testPulledUpThermistor() {
    CHECK(pulledUpNtc(1650U).state == TempState::kOk && pulledUpNtc(1650U).deci_c == 250);
    CHECK(pulledUpNtc(3220U).state == TempState::kOpen);
    CHECK(pulledUpNtc(80U).state == TempState::kShort);
}

// DeWalt: B+ and the thermistor contact through equal 29.2 kOhm dividers, 100 Ohm in series inside the pack.
uint16_t contactPinMv(double pack_v, double ntc_ohm) {
    return static_cast<uint16_t>(pack_v * 1000.0 * 2200.0 / (29200.0 + 100.0 + ntc_ohm) + 0.5);
}

void testPackSideThermistor() {
    for (const double pack_v : {12.5, 18.0, 21.0}) {
        const uint16_t bp = static_cast<uint16_t>(pack_v * 1000.0 * 2200.0 / 29200.0 + 0.5);
        const struct { double ohm; int deci_c; } points[] = {{33000, 0}, {10000, 250}, {5330, 400}, {3605, 500}};
        for (const auto& point : points) {
            const Temperature t = packSideNtc(bp, contactPinMv(pack_v, point.ohm));
            CHECK(t.state == TempState::kOk);
            CHECK(std::abs(t.deci_c - point.deci_c) <= 15);     // millivolt steps cost up to 1.5 C
        }
        CHECK(packSideNtc(bp, 0U).state == TempState::kOpen);
        CHECK(packSideNtc(bp, bp).state == TempState::kShort);
        CHECK(packSideNtc(bp, static_cast<uint16_t>(bp + 3U)).state == TempState::kShort);
        CHECK(packSideNtc(bp, contactPinMv(pack_v, 0.0)).state == TempState::kShort);
    }
    CHECK(packSideNtc(0U, 0U).state == TempState::kAbsent);
    CHECK(packSideNtc(339U, 250U).state == TempState::kAbsent);
}

void testFourthDewaltTapIsPb0() {
    AdcHardware hardware;
    static constexpr apins::GpioRef taps[] = {apins::P7, apins::P8, apins::P9, apins::P15};
    BrandIo io;
    io.taps = taps;
    io.tap_count = 4;
    Stm32AdapterHal hal(io);
    GPIOB->MODER = 0;
    hal.init();
    CHECK(pinMode(GPIOB, 0U) == kAnalog);
    ADC1->DR = 1000U;
    CHECK(hal.readCellTapMv(3U) == 805U);
    CHECK(ADC1->CHSELR == ADC_CHSELR_CHSEL8);
}

class QuietHal final : public IAdapterHal {
public:
    uint8_t bleed{0};
    uint16_t readCellTapMv(uint8_t) override { return 0; }
    Temperature readTemperature() override { return {TempState::kOk, 250}; }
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
    testDataLinesAreReleasedAtStart();
    testMilwaukeeLineIsLowWhenClosed();
    testBitsGoOutAndComeIn();
    testHikokiPairAndForeignVoltage();
    testOnlySerialBrandsHaveAPort();
    testMakitaPadsAndSilentLine();
    testAbsentThermistorIsNotMeasured();
    testPulledUpThermistor();
    testPackSideThermistor();
    testFourthDewaltTapIsPb0();
    testBaseReadsIdentityWithRepeatedStart();
    testBaseWritesACommand();
    if (failures == 0) { std::printf("test_stm32_hal: ALL PASS\n"); }
    return failures == 0 ? 0 : 1;
}
