#pragma once
// ESP32-S3 HAL for CellBridgeService + SmartAdapterProxy.
// Pin numbers come from the generated PinMap.hpp (spec.yaml SSOT) — never
// hard-code here; if a macro is missing the build fails, by design.
#include "cellbridge/HalInterfaces.hpp"
#include "cellbridge/SmartAdapterProtocol.hpp"
#include "cellbridge/PinMap.hpp"
#include "ina228.hpp"
#include "st7789.hpp"
#include "nor_vault.hpp"
#include <mutex>

namespace cellbridge::hal {

// I2C1 dock bus (GPIO15 SDA / GPIO16 SCL, 100 kHz per contract) + adapter
// power/reset strap GPIOs.
class Esp32DockBus final : public II2cBus {
public:
    bool init();
    bool write(uint8_t addr7, const uint8_t* data, std::size_t len) override;
    bool read(uint8_t addr7, uint8_t* out, std::size_t len) override;
    bool writeRead(uint8_t addr7, const uint8_t* tx, std::size_t tx_len,
                   uint8_t* rx, std::size_t rx_len) override;
    void setAdapterReset(bool assert_low) override;
    void setAdapterBoot0(bool assert_high) override;
    void setAdapter3v3(bool enable) override;
    void setAdapterVbus(bool enable);
    void delayMs(uint32_t ms) override;
};

// I2C0 internal bus (GPIO8 SDA / GPIO9 SCL) for INA228 register access.
class Esp32RawI2c final : public II2cRaw {
public:
    bool init();
    bool writeReg16(uint8_t addr7, uint8_t reg, uint16_t value) override;
    bool readReg16(uint8_t addr7, uint8_t reg, uint16_t& value) override;
    bool readReg24(uint8_t addr7, uint8_t reg, int32_t& value) override;
};

// SPI2, shared with the display (separate chip select).
class Esp32NorSpi final : public INorSpi {
public:
    bool init();
    bool exchange(const uint8_t* tx, uint8_t* rx, std::size_t len) override;
    void delayMs(uint32_t ms) override;
};

class Esp32PowerStage final : public IPowerStageHal {
public:
    Esp32PowerStage(Ina228& ina) noexcept : ina_(ina) {}
    bool init();   // returns false if INA228 alert read-back fails -> pulses refused

    Millivolts readPackVoltage() override;
    Millivolts readPackVoltageAccurate();   // INA228, -1 on failure
    Milliamps readPackCurrent() override;
    bool isExternal24VPresent() const override;
    bool isHardwareFaultLatched() const override;
    bool isFlexVoltInterlockClosed() const override;
    void setHvContactor(bool enable) override;
    void setWakeTrickleCurrent(bool enable) override;
    void runLoadPulse(Milliamps pulse_ma, uint16_t duration_ms) override;
    void setBalanceBleedMask(uint8_t cell_mask) override;
    PulseIrRaw runPulseIrSampling() override;
    [[nodiscard]] bool alertPathVerified() const noexcept { return ina_ok_; }

private:
    Ina228& ina_;
    bool ina_ok_{false};
};

// Comms: ID-EEPROM strap read on dock bus; 1-Wire/UART/CAN vendor transports
// are the adapter's job — those methods return "unsupported" honestly.
class Esp32CommsBus final : public ICommsBusHal {
public:
    explicit Esp32CommsBus(Esp32DockBus& dock) noexcept : dock_(dock) {}
    bool readAdapterIdEeprom(AdapterDescriptor& out_desc) override;
    std::size_t oneWireTransact(const uint8_t*, std::size_t, uint8_t*, std::size_t) override { return 0; }
    std::size_t uartTransact(uint32_t, uint8_t, bool, const uint8_t*, std::size_t,
                             uint8_t*, std::size_t) override { return 0; }
    bool canFdReceivePassive(uint32_t&, uint8_t*, uint8_t&) override { return false; }
private:
    Esp32DockBus& dock_;
};

class Esp32UiHal final : public IUiHal {
public:
    bool init();
    void renderLines(std::string_view l1, std::string_view l2,
                     std::string_view l3, std::string_view l4) override;
    void setDisplayMode(St7789::Mode mode);
    void setStatusLeds(RgbColor power, RgbColor mode, RgbColor verdict) override;
    [[nodiscard]] uint8_t pollButton();           // 0=none 1..3 ladder
private:
    St7789 lcd_;
    std::mutex lcd_mutex_;  // the dock, button and console tasks all draw
};

class Esp32SnapshotStorage final : public ISnapshotStorageHal {
public:
    bool init();   // checks JEDEC ID of the MD25Q128SIG
    [[nodiscard]] uint32_t jedecId() const { return nor_.jedecId(); }
    bool writeSector(uint32_t slot, const uint8_t* data, std::size_t len) override;
    bool readSector(uint32_t slot, uint8_t* out, std::size_t len) const override;
    [[nodiscard]] bool selfTest() { return nor_.init() && nor_.selfTest(); }
private:
    Esp32NorSpi spi_;
    NorVault nor_{spi_};
};

// called first in app_main: every power-driving GPIO low before init
void forceOutputsOffEarly();

}  // namespace cellbridge::hal
