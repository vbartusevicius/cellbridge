#pragma once

#include "cellbridge/IBatteryProtocol.hpp"

namespace cellbridge {

// Reads a HiKOKI pack over T, V and LS after the user has pressed its charge-level button. Register numbers and fields:
// github.com/TheRepairforge/PocketOBI-BSL. Reading only. Packs of the older protocol (they answer "O") are not read.
class HikokiProtocol final : public IBatteryProtocol {
public:
    [[nodiscard]] VendorId vendorId() const noexcept override { return VendorId::HikokiMultiVolt; }
    [[nodiscard]] std::string_view name() const noexcept override { return "HiKOKI MultiVolt"; }
    [[nodiscard]] ProtocolCapabilities capabilities() const noexcept override { return {true, false, false, false}; }
    [[nodiscard]] bool readTelemetry(ICommsBusHal& bus, IPowerStageHal& pwr, PackTelemetry& out) const override;
    [[nodiscard]] std::size_t readEepromImage(ICommsBusHal&, uint8_t*, std::size_t) const override { return 0; }
    [[nodiscard]] bool writeSoftLockoutReset(ICommsBusHal&) const override { return false; }
    [[nodiscard]] bool restoreEepromImage(ICommsBusHal&, const uint8_t*, std::size_t) const override { return false; }
};

}  // namespace cellbridge
