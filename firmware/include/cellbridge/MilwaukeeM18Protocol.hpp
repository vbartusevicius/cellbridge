#pragma once

#include "cellbridge/IBatteryProtocol.hpp"

namespace cellbridge {

// Reads a Milwaukee M18 pack over J1 and J2. Addresses and layouts: github.com/mnh-jansson/m18-protocol.
// Reading only: the pack also has a write command, and the adapter refuses it.
class MilwaukeeM18Protocol final : public IBatteryProtocol {
public:
    [[nodiscard]] VendorId vendorId() const noexcept override { return VendorId::MilwaukeeM18; }
    [[nodiscard]] std::string_view name() const noexcept override { return "Milwaukee M18"; }
    [[nodiscard]] ProtocolCapabilities capabilities() const noexcept override { return {true, false, false, false}; }
    [[nodiscard]] bool readTelemetry(ICommsBusHal& bus, IPowerStageHal& pwr, PackTelemetry& out) const override;
    [[nodiscard]] std::size_t readEepromImage(ICommsBusHal&, uint8_t*, std::size_t) const override { return 0; }
    [[nodiscard]] bool writeSoftLockoutReset(ICommsBusHal&) const override { return false; }
    [[nodiscard]] bool restoreEepromImage(ICommsBusHal&, const uint8_t*, std::size_t) const override { return false; }
};

}  // namespace cellbridge
