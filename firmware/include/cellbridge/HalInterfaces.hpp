#pragma once

#include "cellbridge/Types.hpp"

#include <cstddef>
#include <cstdint>

namespace cellbridge {

// Interface Segregation Principle (ISP): small, focused hardware contracts

class IPowerStageHal {
public:
    virtual ~IPowerStageHal() = default;
    [[nodiscard]] virtual Millivolts readPackVoltage() = 0;
    [[nodiscard]] virtual Milliamps readPackCurrent() = 0;
    // readPackVoltage must return a NEGATIVE Millivolts value when the
    // HV-sense ADC cannot measure (channel fault) — never a fake 0/25 V.
    [[nodiscard]] virtual bool isExternal24VPresent() const = 0;
    [[nodiscard]] virtual bool isHardwareFaultLatched() const = 0;
    [[nodiscard]] virtual bool isFlexVoltInterlockClosed() const = 0;
    virtual void setHvContactor(bool enable) = 0;
    virtual void setWakeTrickleCurrent(bool enable) = 0;
    virtual void runLoadPulse(Milliamps pulse_ma, uint16_t duration_ms) = 0;
    virtual void setBalanceBleedMask(uint8_t cell_mask) = 0;

    // Pulse-IR timing-critical sampling. Turns on HV_SENSE_EN, settles 10 ms,
    // averages >=8 VBUS readings, fires the pulse, samples VSHUNT and VBUS
    // from 2.5 ms to 4.3 ms after the trigger edge (never after 4.3 ms), then
    // turns off HV_SENSE_EN. Total time < 40 ms. Returns raw µV values.
    struct PulseIrRaw {
        int32_t bus_before_uv{0};    // averaged VBUS before pulse (µV at INA228 pin)
        int32_t bus_during_uv{0};    // averaged VBUS during pulse (µV)
        int32_t shunt_during_uv{0};  // averaged VSHUNT during pulse (µV across shunt)
        int32_t rail_drift_mv{0};    // max VBUS drift across pre-pulse window (mV)
        bool alert_tripped{false};   // INA228 ALERT latched during pulse
        bool read_ok{false};         // all I2C reads succeeded
    };
    [[nodiscard]] virtual PulseIrRaw runPulseIrSampling() = 0;
};

class ICommsBusHal {
public:
    virtual ~ICommsBusHal() = default;
    [[nodiscard]] virtual bool readAdapterIdEeprom(AdapterDescriptor& out_desc) = 0;
    [[nodiscard]] virtual std::size_t oneWireTransact(
        const uint8_t* tx, std::size_t tx_len, uint8_t* rx, std::size_t rx_cap) = 0;
    [[nodiscard]] virtual std::size_t uartTransact(
        uint32_t baud, uint8_t stop_bits, bool half_duplex,
        const uint8_t* tx, std::size_t tx_len, uint8_t* rx, std::size_t rx_cap) = 0;
    [[nodiscard]] virtual bool canFdReceivePassive(uint32_t& can_id, uint8_t* data, uint8_t& len) = 0;
};

class ISnapshotStorageHal {
public:
    virtual ~ISnapshotStorageHal() = default;
    [[nodiscard]] virtual bool writeSector(uint32_t slot, const uint8_t* data, std::size_t len) = 0;
    [[nodiscard]] virtual bool readSector(uint32_t slot, uint8_t* out, std::size_t len) const = 0;
};

struct RgbColor {
    uint8_t r{0};
    uint8_t g{0};
    uint8_t b{0};
};

class IUiHal {
public:
    virtual ~IUiHal() = default;
    virtual void renderLines(std::string_view l1, std::string_view l2,
                             std::string_view l3, std::string_view l4) = 0;
    virtual void setStatusLeds(RgbColor power_led, RgbColor mode_led, RgbColor verdict_led) = 0;
};

}  // namespace cellbridge
