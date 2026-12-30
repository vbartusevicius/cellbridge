// STM32G031F8P6 IAdapterHal: I2C1 slave @0x60 (PB6/PB7, same pins
// the AN4221 ROM loader uses), ADC cell taps + NTC, GPIO outputs, TIM2: 1 kHz
// tick and the serial line to the pack. IWDG is armed/fed by main.cpp.
#include "hal_stm32.h"
#include "stm32g031xx.h"
#include "../../adapter/OneWire.hpp"

#include <cstddef>

volatile uint32_t g_ms;
cellbridge::adapter::I2cMailbox* g_mailbox;

namespace {

GPIO_TypeDef* portOf(uint8_t port) {
    switch (port) {
        case 0: return GPIOA;
        case 1: return GPIOB;
        default: return GPIOC;
    }
}

void gpioOutputLow(const apins::GpioRef& g) {   // open-drain-safe: write 0 first
    GPIO_TypeDef* p = portOf(g.port);
    p->BRR = 1U << g.pin;                       // drive low BEFORE enabling
    p->MODER = (p->MODER & ~(3UL << (g.pin * 2U))) | (1UL << (g.pin * 2U));
}
void gpioInput(const apins::GpioRef& g) { portOf(g.port)->MODER &= ~(3UL << (g.pin * 2U)); }
void gpioAnalog(const apins::GpioRef& g) {
    GPIO_TypeDef* p = portOf(g.port);
    p->MODER |= (3UL << (g.pin * 2U));
    p->PUPDR &= ~(3UL << (g.pin * 2U));
}
void gpioSet(const apins::GpioRef& g, bool on) {
    GPIO_TypeDef* p = portOf(g.port);
    if (on) { p->BSRR = 1U << g.pin; } else { p->BRR = 1U << g.pin; }
}
bool gpioGet(const apins::GpioRef& g) {
    return (portOf(g.port)->IDR & (1U << g.pin)) != 0U;
}

}  // namespace

// ---------------------------------------------------------------------------
// I2C1 slave. The clock is stretched while an interrupt is pending, so the reply can be built after the read address.
// ---------------------------------------------------------------------------
void i2cInit(uint8_t addr7) {
    RCC->APBENR1 |= RCC_APBENR1_I2C1EN;
    // PB6 = SCL (pad 20), PB7 = SDA (pad 1): AF6 (DS12992 table 14), open drain, pull-up
    for (uint8_t pin = 6; pin <= 7; ++pin) {
        GPIOB->OTYPER |= 1U << pin;
        GPIOB->PUPDR = (GPIOB->PUPDR & ~(3UL << (pin * 2U))) | (1UL << (pin * 2U));
        GPIOB->AFR[0] = (GPIOB->AFR[0] & ~(0xFUL << (pin * 4U))) | (6UL << (pin * 4U));
        GPIOB->MODER = (GPIOB->MODER & ~(3UL << (pin * 2U))) | (2UL << (pin * 2U));
    }
    I2C1->CR1 = 0;
    // RM0444 rev 6 table 173, 16 MHz, 100 kHz
    I2C1->TIMINGR = (0x3UL << I2C_TIMINGR_PRESC_Pos) | (0x4UL << I2C_TIMINGR_SCLDEL_Pos) |
                    (0x2UL << I2C_TIMINGR_SDADEL_Pos) | (0xFUL << I2C_TIMINGR_SCLH_Pos) |
                    (0x13UL << I2C_TIMINGR_SCLL_Pos);
    I2C1->OAR1 = I2C_OAR1_OA1EN | (static_cast<uint32_t>(addr7) << 1U);
    I2C1->CR1 = I2C_CR1_RXIE | I2C_CR1_TXIE | I2C_CR1_ADDRIE | I2C_CR1_STOPIE | I2C_CR1_ERRIE | I2C_CR1_PE;
    NVIC_SetPriority(I2C1_IRQn, 1U);  // below TIM2: a mailbox reply must not shift the bits of the serial line
    NVIC_EnableIRQ(I2C1_IRQn);
}

extern "C" void I2c1_Irq() {
    const uint32_t isr = I2C1->ISR;
    I2C1->ICR = isr & (I2C_ICR_BERRCF | I2C_ICR_ARLOCF | I2C_ICR_OVRCF | I2C_ICR_NACKCF);
    if (g_mailbox == nullptr) {
        I2C1->ICR = I2C_ICR_ADDRCF | I2C_ICR_STOPCF;
        return;
    }
    // The last byte of a write can still wait here when the next address or the STOP has already arrived.
    if ((isr & I2C_ISR_RXNE) != 0U) { g_mailbox->onReceived(static_cast<uint8_t>(I2C1->RXDR)); }
    if ((isr & I2C_ISR_STOPF) != 0U) {
        I2C1->ICR = I2C_ICR_STOPCF;
        g_mailbox->onStop();
    }
    if ((isr & I2C_ISR_ADDR) != 0U) {
        const bool master_reads = (isr & I2C_ISR_DIR) != 0U;
        g_mailbox->onAddressed(master_reads);
        if (master_reads) { I2C1->ISR = I2C_ISR_TXE; }  // drops a byte left over from the last read
        I2C1->ICR = I2C_ICR_ADDRCF;
        return;
    }
    if ((isr & I2C_ISR_TXIS) != 0U) { I2C1->TXDR = g_mailbox->nextToSend(); }
}

// ---------------------------------------------------------------------------
// TIM2: free-running 1 MHz counter (PSC 15, ARR 0xFFFF). CC1 = 1 kHz tick, CC3 = next bit to send, CC2 = time of an
// edge on PA1, where every serial brand has its receive contact (DS12992: PA1 has no USART receive function).
// ---------------------------------------------------------------------------
namespace {
constexpr uint32_t kTimerTop = 0xFFFFU;
constexpr uint32_t kTickUs = 1000U;

class GpioOneWireLine final : public cellbridge::adapter::IOneWireLine {
public:
    GpioOneWireLine(const apins::GpioRef& rx, const apins::GpioRef& tx) noexcept : rx_(rx), tx_(tx) {}

    void pullLow() override { gpioSet(tx_, true); }
    void release() override { gpioSet(tx_, false); }
    bool isHigh() const override { return gpioGet(rx_); }
    void delayUs(uint32_t us) override {
        const uint16_t start = static_cast<uint16_t>(TIM2->CNT);
        while (static_cast<uint16_t>(TIM2->CNT - start) < us) { }
    }
    // The host tests compile this file too: their processor has no such instruction.
#if defined(__arm__)
    void beginTimed() override { __disable_irq(); }
    void endTimed() override { __enable_irq(); }
#else
    void beginTimed() override {}
    void endTimed() override {}
#endif

private:
    apins::GpioRef rx_;
    apins::GpioRef tx_;
};
}  // namespace

void tim2Init() {
    RCC->APBENR1 |= RCC_APBENR1_TIM2EN;
    TIM2->PSC = 15U;
    TIM2->ARR = kTimerTop;
    TIM2->CCR1 = kTickUs;
    TIM2->EGR = TIM_EGR_UG;              // loads the prescaler now, not after the first overflow
    TIM2->SR = 0;
    TIM2->DIER = 2U;                     // CC1IE
    TIM2->CR1 = 1U;
    NVIC_SetPriority(TIM2_IRQn, 0U);
    NVIC_EnableIRQ(TIM2_IRQn);
}

namespace {
class GpioSerialPort final : public cellbridge::adapter::ISerialPort {
public:
    void assignPins(const cellbridge::adapter::BrandIo& io) { io_ = &io; }
    [[nodiscard]] bool isPresent() const { return io_ != nullptr && io_->serial_rx.port != 0xFF; }

    bool open(const cellbridge::adapter::SerialFormat& format) override {
        if (carriesForeignVoltage()) { return false; }
        bit_us_ = format.bit_us;
        uart_.open(format);
        drive(true);
        captureEdges();
        return true;
    }
    void close() override {
        TIM2->DIER &= ~(TIM_DIER_CC2IE | TIM_DIER_CC3IE);  // first: the interrupt drives the pins
        uart_.close();
        for (uint8_t i = 0; i < io_->driver_count; ++i) { gpioOutputLow(io_->drivers[i]); }
    }
    void send(const uint8_t* bytes, std::size_t len) override {
        uart_.send(bytes, len);
        TIM2->CCR3 = (TIM2->CNT + bit_us_) & kTimerTop;
        TIM2->SR = ~static_cast<uint32_t>(TIM_SR_CC3IF);
        TIM2->DIER |= TIM_DIER_CC3IE;
    }
    const cellbridge::adapter::SoftUart& uart() const override { return uart_; }

    void onBit() {
        drive(uart_.nextLevel());
        if (uart_.sending()) {
            TIM2->CCR3 = (TIM2->CCR3 + bit_us_) & kTimerTop;
        } else {
            TIM2->DIER &= ~TIM_DIER_CC3IE;
        }
    }
    void onEdge() {
        uart_.onEdge(gpioGet(io_->serial_rx) != io_->serial_inverted, static_cast<uint16_t>(TIM2->CCR2));
    }
    void onTime() { uart_.onTime(static_cast<uint16_t>(TIM2->CNT)); }

private:
    void drive(bool mark) {
        gpioSet(io_->serial_tx, mark != io_->serial_inverted);
        if (io_->serial_tx_n.port != 0xFF) { gpioSet(io_->serial_tx_n, mark == io_->serial_inverted); }
    }
    [[nodiscard]] bool carriesForeignVoltage() const {
        // More than 3.3 V on a contact reaches the pin through the clamp and gives the converter's highest value. The
        // board's own pull-ups come within a few mV of it, so nothing less may count.
        constexpr uint16_t kForeignMv = 3300U;
        for (uint8_t i = 0; i < io_->watched_count; ++i) {
            gpioAnalog(io_->watched[i]);
            if (adcReadMv(io_->watched[i].adc_ch) >= kForeignMv) { return true; }
        }
        return false;
    }
    void captureEdges() {
        const apins::GpioRef& rx = io_->serial_rx;
        constexpr uint32_t kTim2Function = 2U;
        GPIOA->AFR[0] = (GPIOA->AFR[0] & ~(0xFUL << (rx.pin * 4U))) | (kTim2Function << (rx.pin * 4U));
        GPIOA->MODER = (GPIOA->MODER & ~(3UL << (rx.pin * 2U))) | (2UL << (rx.pin * 2U));
        constexpr uint32_t kFilterHalfUs = TIM_CCMR1_IC2F_0 | TIM_CCMR1_IC2F_1;  // 8 samples at 16 MHz
        TIM2->CCMR1 = TIM_CCMR1_CC2S_0 | kFilterHalfUs;
        TIM2->CCER = TIM_CCER_CC2E | TIM_CCER_CC2P | TIM_CCER_CC2NP;             // both edges
        TIM2->SR = ~static_cast<uint32_t>(TIM_SR_CC2IF);
        TIM2->DIER |= TIM_DIER_CC2IE;
    }

    const cellbridge::adapter::BrandIo* io_{nullptr};
    cellbridge::adapter::SoftUart uart_{};
    uint16_t bit_us_{0U};
};
GpioSerialPort g_serial;

void releaseDataLines(const cellbridge::adapter::BrandIo& io) {
    if (g_serial.isPresent()) {
        g_serial.close();
        return;
    }
    for (uint8_t i = 0; i < io.driver_count; ++i) { gpioOutputLow(io.drivers[i]); }
}
}  // namespace

extern "C" void Tim2_Irq() {
    const uint32_t sr = TIM2->SR;
    TIM2->SR = ~sr;
    const uint32_t wanted = sr & TIM2->DIER;
    if ((wanted & TIM_SR_CC3IF) != 0U) { g_serial.onBit(); }
    if ((wanted & TIM_SR_CC2IF) != 0U) { g_serial.onEdge(); }
    if ((sr & TIM_SR_CC1IF) != 0U) {
        TIM2->CCR1 = (TIM2->CCR1 + kTickUs) & kTimerTop;  // TIM2 has 32-bit registers, the counter wraps at 16
        ++g_ms;
        if (g_serial.isPresent()) { g_serial.onTime(); }
    }
}

// ---------------------------------------------------------------------------
// ADC on HSI16, 12 bit, reference VDDA = 3.3 V. Order of the steps: RM0444 15.3.2 to 15.3.6.
// ---------------------------------------------------------------------------
namespace {
constexpr uint32_t kLoopsPer20Us = 20U * 16U;  // at least one 16 MHz clock per loop; tADCVREG_STUP is 20 us at most
constexpr uint32_t kCalibrationMax = 0x7FU;

void adcSelect(uint32_t channels) {
    if (ADC1->CHSELR == channels) { return; }  // no CCRDY without a change
    ADC1->ISR = ADC_ISR_CCRDY;
    ADC1->CHSELR = channels;
    while ((ADC1->ISR & ADC_ISR_CCRDY) == 0U) { }
}
}  // namespace

void adcInit() {
    RCC->APBENR2 |= RCC_APBENR2_ADCEN;
    ADC1->CR = ADC_CR_ADVREGEN;
    for (volatile uint32_t i = 0; i < kLoopsPer20Us; i = i + 1U) { }
    ADC1->CR = ADC_CR_ADVREGEN | ADC_CR_ADCAL;
    while ((ADC1->CR & ADC_CR_ADCAL) != 0U) { }
    const uint32_t factor = (ADC1->CALFACT & kCalibrationMax) + 1U;
    ADC1->SMPR = 0x7U;                     // 160.5 cycles: slow taps + 10 nF
    ADC1->ISR = ADC_ISR_ADRDY;
    ADC1->CR = ADC_CR_ADVREGEN | ADC_CR_ADEN;
    while ((ADC1->ISR & ADC_ISR_ADRDY) == 0U) { }
    ADC1->CALFACT = factor < kCalibrationMax ? factor : kCalibrationMax;
}

uint16_t adcReadMv(uint8_t ch) {
    adcSelect(1UL << ch);
    ADC1->CR = ADC_CR_ADVREGEN | ADC_CR_ADSTART;
    while ((ADC1->ISR & ADC_ISR_EOC) == 0U) { }
    return static_cast<uint16_t>((ADC1->DR * 3300U) / 4095U);  // reading DR clears EOC
}

namespace {
// NTC 10k at 25 C, Beta 3950
int16_t ntcDeciC(uint32_t r_ohm) {
    static const uint32_t kLut[] = {
        // R (ohm) @ -20,-10,0,10,20,25,30,40,50,60,70,80 C
        97000, 55300, 33000, 19900, 12490, 10000, 8057, 5330, 3605, 2490, 1753, 1258,
    };
    static const int16_t kTemp[] = {-200, -100, 0, 100, 200, 250, 300, 400, 500, 600, 700, 800};
    if (r_ohm >= kLut[0]) { return kTemp[0]; }
    for (uint8_t i = 1; i < 12; ++i) {
        if (r_ohm >= kLut[i]) {
            const uint32_t num = static_cast<uint32_t>(kLut[i - 1] - r_ohm);
            const uint32_t den = static_cast<uint32_t>(kLut[i - 1] - kLut[i]);
            return static_cast<int16_t>(kTemp[i - 1] +
                   (num * static_cast<uint32_t>(kTemp[i] - kTemp[i - 1])) / den);
        }
    }
    return kTemp[11];
}
}  // namespace

namespace cellbridge::adapter {

Temperature pulledUpNtc(uint16_t pin_mv) {
    constexpr uint32_t kPullUpOhm = 10000U, kRailMv = 3300U;
    constexpr uint16_t kOpenMv = 3220U, kShortMv = 80U;
    if (pin_mv >= kOpenMv) { return {TempState::kOpen, 0}; }
    if (pin_mv <= kShortMv) { return {TempState::kShort, 0}; }
    return {TempState::kOk, ntcDeciC((kPullUpOhm * pin_mv) / (kRailMv - pin_mv))};
}

Temperature packSideNtc(uint16_t pack_pin_mv, uint16_t contact_pin_mv) {
    constexpr int32_t kDividerOhm = 27000 + 2200;
    constexpr int32_t kPackSeriesOhm = 100;     // inside the pack, in series with the thermistor
    constexpr int32_t kShortOhm = 500;          // the thermistor has more up to 110 C
    constexpr uint16_t kPackPresentMv = 340U;   // 4.5 V at B+
    constexpr uint16_t kOpenMv = 10U;
    if (pack_pin_mv < kPackPresentMv) { return {}; }
    if (contact_pin_mv <= kOpenMv) { return {TempState::kOpen, 0}; }
    const int32_t drop_mv = static_cast<int32_t>(pack_pin_mv) - contact_pin_mv;
    const int32_t ntc_ohm = kDividerOhm * drop_mv / contact_pin_mv - kPackSeriesOhm;
    if (ntc_ohm < kShortOhm) { return {TempState::kShort, 0}; }
    return {TempState::kOk, ntcDeciC(static_cast<uint32_t>(ntc_ohm))};
}

void Stm32AdapterHal::init() {
    g_serial.assignPins(io_);
    allOutputsOff();
    for (uint8_t i = 0; i < io_.bleed_count; ++i) { gpioOutputLow(io_.bleed[i]); }
    for (uint8_t i = 0; i < io_.tap_count; ++i) { gpioAnalog(io_.taps[i]); }
    if (io_.th_ntc.port != 0xFF) { gpioAnalog(io_.th_ntc); }
    if (io_.pack_sense.port != 0xFF) { gpioAnalog(io_.pack_sense); }
    if (io_.one_wire_rx.port != 0xFF) { gpioInput(io_.one_wire_rx); }
    // ADAPT_INT_N (PC15): open-drain, released high = no fault at boot
    GPIOC->OTYPER |= 1U << 15;
    GPIOC->BSRR = 1U << 15;
    GPIOC->MODER = (GPIOC->MODER & ~(3UL << 30U)) | (1UL << 30U);
}

uint16_t Stm32AdapterHal::readCellTapMv(uint8_t tap) {
    if (tap >= io_.tap_count) { return 0; }
    return adcReadMv(io_.taps[tap].adc_ch);
}
Temperature Stm32AdapterHal::readTemperature() {
    if (io_.th_ntc.port == 0xFF) { return {}; }
    const uint16_t contact_mv = adcReadMv(io_.th_ntc.adc_ch);
    return io_.pack_sense.port == 0xFF ? pulledUpNtc(contact_mv)
                                       : packSideNtc(adcReadMv(io_.pack_sense.adc_ch), contact_mv);
}
void Stm32AdapterHal::setBleedMask(uint8_t mask) {
    for (uint8_t i = 0; i < io_.bleed_count; ++i) {
        gpioSet(io_.bleed[i], (mask & (1U << i)) != 0U);
    }
}
void Stm32AdapterHal::setOneWireEnable(bool on) { gpioSet(io_.one_wire_enable, on); }
ISerialPort* Stm32AdapterHal::serialPort() { return io_.serial_rx.port == 0xFF ? nullptr : &g_serial; }
bool Stm32AdapterHal::exchangeOneWire(const uint8_t* tx, std::size_t tx_len, uint8_t* rx, std::size_t rx_len) {
    GpioOneWireLine line(io_.one_wire_rx, io_.one_wire_tx);
    return oneWireExchange(line, tx, tx_len, rx, rx_len);
}
void Stm32AdapterHal::raiseFaultIrq() { GPIOC->BRR = 1U << 15; }
void Stm32AdapterHal::allOutputsOff() {
    releaseDataLines(io_);
    for (uint8_t i = 0; i < io_.bleed_count; ++i) { gpioSet(io_.bleed[i], false); }
    GPIOC->BSRR = 1U << 15;
}
uint32_t Stm32AdapterHal::millis() const { return g_ms; }

}  // namespace cellbridge::adapter
