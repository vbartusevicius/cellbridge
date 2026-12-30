#pragma once

#include "cellbridge/IBatteryProtocol.hpp"

namespace cellbridge {

// Reads a Makita LXT pack over its 1-Wire contact. Commands and layouts: github.com/rosvall/makita-lxt-protocol.
// Reading only: clearing a lock would need commands that write to the pack, and none has been proven here.
class MakitaLxtProtocol final : public IBatteryProtocol {
public:
    [[nodiscard]] VendorId vendorId() const noexcept override { return VendorId::MakitaLxt18V; }
    [[nodiscard]] std::string_view name() const noexcept override { return "Makita LXT 18V"; }
    [[nodiscard]] ProtocolCapabilities capabilities() const noexcept override { return {true, false, false, false}; }
    [[nodiscard]] bool readTelemetry(ICommsBusHal& bus, IPowerStageHal& pwr, PackTelemetry& out) const override;
    [[nodiscard]] std::size_t readEepromImage(ICommsBusHal&, uint8_t*, std::size_t) const override { return 0; }
    [[nodiscard]] bool writeSoftLockoutReset(ICommsBusHal&) const override { return false; }
    [[nodiscard]] bool restoreEepromImage(ICommsBusHal&, const uint8_t*, std::size_t) const override { return false; }
};

}  // namespace cellbridge
