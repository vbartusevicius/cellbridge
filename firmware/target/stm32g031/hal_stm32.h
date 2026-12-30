#pragma once
// Target HAL plumbing shared between main.cpp and hal_stm32.cpp.
#include "pins.h"
#include "../../adapter/AdapterCore.hpp"
#include "../../adapter/I2cMailbox.hpp"

extern volatile uint32_t g_ms;
extern cellbridge::adapter::I2cMailbox* g_mailbox;

void i2cInit(uint8_t addr7);
void tim2Init();
void adcInit();
void usart2Init(uint32_t baud);
// DS12992: PA1 has no USART2_RX/LPUART1_RX alternate function — Milwaukee's
// MIL_RXD (pad8) is received via TIM2_CH2 input capture + software UART.
void uartRxCaptureInit(const apins::GpioRef& rx, uint32_t baud);
uint16_t adcReadMv(uint8_t ch);
int16_t ntcDeciC(uint16_t mv);

namespace cellbridge::adapter {

class Stm32AdapterHal final : public IAdapterHal {
public:
    Stm32AdapterHal(const BrandConfig& /*cfg*/,
                    const apins::GpioRef* taps, uint8_t tap_count,
                    apins::GpioRef th_ntc, apins::GpioRef interlock,
                    apins::GpioRef boost_en, apins::GpioRef vin_sns,
                    const apins::GpioRef* bleed, uint8_t bleed_count,
                    apins::GpioRef tx_gate) noexcept
        : taps_(taps), tap_count_(tap_count), th_(th_ntc),
          ilock_(interlock), bst_(boost_en), vin_(vin_sns),
          bleed_(bleed), bleed_count_(bleed_count), tx_gate_(tx_gate) {}

    void init();
    // Configure deferred analog inputs (PA13/SWDIO pads) — call only after
    // start-up so SWD stays attachable during early boot on non-DeWalt brands.
    void lateAnalogInit();

    uint16_t readCellTapMv(uint8_t tap) override;
    int16_t readTempDeciC() override;
    uint8_t readTempState() override;
    bool interlockClosed() override;
    void setBoostEnable(bool on) override;
    void setBleedMask(uint8_t mask) override;
    void setVendorLineDrive(uint8_t line, bool on) override;
    void raiseFaultIrq() override;
    void allOutputsOff() override;
    uint32_t millis() const override;

private:
    const apins::GpioRef* taps_;
    uint8_t tap_count_;
    apins::GpioRef th_;
    apins::GpioRef ilock_;
    apins::GpioRef bst_;
    apins::GpioRef vin_;
    const apins::GpioRef* bleed_;
    uint8_t bleed_count_;
    apins::GpioRef tx_gate_;
    bool usart_on_{false};
};

}  // namespace cellbridge::adapter
