#pragma once

#include "cellbridge/IBatteryProtocol.hpp"

namespace cellbridge {

// Reads a Makita XGT pack over TR. Messages: a recording of Makita's own tester (sites.google.com/view/xgtdata) and
// github.com/twaymouth/XGT-Tester. The published reset erases the pack's history and can ruin it: it is left out.
class MakitaXgtProtocol final : public IBatteryProtocol {
public:
    [[nodiscard]] VendorId vendorId() const noexcept override { return VendorId::MakitaXgt40V; }
    [[nodiscard]] std::string_view name() const noexcept override { return "Makita XGT 40V"; }
    [[nodiscard]] ProtocolCapabilities capabilities() const noexcept override { return {true, false, false, false}; }
    [[nodiscard]] bool readTelemetry(ICommsBusHal& bus, IPowerStageHal& pwr, PackTelemetry& out) const override;
    [[nodiscard]] std::size_t readEepromImage(ICommsBusHal&, uint8_t*, std::size_t) const override { return 0; }
    [[nodiscard]] bool writeSoftLockoutReset(ICommsBusHal&) const override { return false; }
    [[nodiscard]] bool restoreEepromImage(ICommsBusHal&, const uint8_t*, std::size_t) const override { return false; }
};

}  // namespace cellbridge
