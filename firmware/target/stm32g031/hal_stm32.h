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
uint16_t adcReadMv(uint8_t ch);

namespace cellbridge::adapter {

constexpr apins::GpioRef kUnused{0xFF, 0, 0xFF};

// The brand's own pads. Order of the fields = order of the rows in main.cpp.
struct BrandIo {
    const apins::GpioRef* taps{nullptr};
    uint8_t tap_count{0};
    const apins::GpioRef* bleed{nullptr};
    uint8_t bleed_count{0};
    const apins::GpioRef* drivers{nullptr};  // outputs towards the pack's data contacts, off = low
    uint8_t driver_count{0};
    apins::GpioRef th_ntc{kUnused};
    apins::GpioRef pack_sense{kUnused};      // divider on B+, only where the thermistor hangs on B+
    apins::GpioRef one_wire_rx{kUnused};
    apins::GpioRef one_wire_tx{kUnused};      // transistor to ground: high = line low
    apins::GpioRef one_wire_enable{kUnused};
    apins::GpioRef serial_rx{kUnused};        // always pad 8: TIM2 channel 2
    apins::GpioRef serial_tx{kUnused};
    apins::GpioRef serial_tx_n{kUnused};      // always the opposite of serial_tx
    bool serial_inverted{false};              // the pins are low when the line is idle
    const apins::GpioRef* watched{nullptr};   // must stay below 3.3 V, or nothing is driven
    uint8_t watched_count{0};
};

// Thermistor from the pin to ground, 10 kOhm pull-up to 3.3 V.
[[nodiscard]] Temperature pulledUpNtc(uint16_t pin_mv);
// Thermistor between B+ and the contact, both seen through equal 27 kOhm / 2.2 kOhm dividers.
[[nodiscard]] Temperature packSideNtc(uint16_t pack_pin_mv, uint16_t contact_pin_mv);

class Stm32AdapterHal final : public IAdapterHal {
public:
    explicit Stm32AdapterHal(const BrandIo& io) noexcept : io_(io) {}

    void init();

    uint16_t readCellTapMv(uint8_t tap) override;
    Temperature readTemperature() override;
    void setBleedMask(uint8_t mask) override;
    void setOneWireEnable(bool on) override;
    ISerialPort* serialPort() override;
    bool exchangeOneWire(const uint8_t* tx, std::size_t tx_len, uint8_t* rx, std::size_t rx_len) override;
    void raiseFaultIrq() override;
    void allOutputsOff() override;
    uint32_t millis() const override;

private:
    const BrandIo io_;
};

}  // namespace cellbridge::adapter
