#pragma once

// Stand-ins for the parts of the base that the data link tests do not look at.
#include "cellbridge/CellBridgeService.hpp"

#include <string>

namespace cellbridge {

class NoFlasher final : public IAdapterFlasher {
    FlashStatus flashAndVerify(const uint8_t*, std::size_t, uint32_t) override { return FlashStatus::kInvalidImage; }
};
class NoImages final : public IAdapterFirmwareStore {
    bool findImage(uint8_t, FirmwareImageView&) const override { return false; }
};

class Power final : public IPowerStageHal {
public:
    int switched_on{0};
    Millivolts readPackVoltage() override { return Millivolts{19500}; }
    Milliamps readPackCurrent() override { return {}; }
    bool isExternal24VPresent() const override { return true; }
    bool isHardwareFaultLatched() const override { return false; }
    void setHvContactor(bool on) override { switched_on += on ? 1 : 0; }
    void setWakeTrickleCurrent(bool on) override { switched_on += on ? 1 : 0; }
    void runLoadPulse(Milliamps, uint16_t) override { ++switched_on; }
    void setBalanceBleedMask(uint8_t mask) override { switched_on += mask != 0U ? 1 : 0; }
    PulseIrRaw runPulseIrSampling() override { ++switched_on; return {}; }
};

class NoStorage final : public ISnapshotStorageHal {
    bool writeSector(uint32_t, const uint8_t*, std::size_t) override { return false; }
    bool readSector(uint32_t, uint8_t*, std::size_t) const override { return false; }
};

class Screen final : public IUiHal {
public:
    std::string verdict{};
    void renderLines(std::string_view, std::string_view, std::string_view, std::string_view l4) override { verdict = l4; }
    void setStatusLeds(RgbColor, RgbColor, RgbColor) override {}
};

}  // namespace cellbridge
