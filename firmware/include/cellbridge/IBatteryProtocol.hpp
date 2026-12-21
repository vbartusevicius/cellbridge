#pragma once

#include "cellbridge/HalInterfaces.hpp"
#include "cellbridge/Types.hpp"

#include <cstddef>
#include <cstdint>
#include <string_view>

namespace cellbridge {

// Strategy Pattern + Open/Closed Principle (OCP): add new battery brands by implementing
// IBatteryProtocol and registering with ProtocolRegistry — zero edits to core logic!
class IBatteryProtocol {
public:
    virtual ~IBatteryProtocol() = default;

    [[nodiscard]] virtual VendorId vendorId() const noexcept = 0;
    [[nodiscard]] virtual std::string_view name() const noexcept = 0;
    [[nodiscard]] virtual ProtocolCapabilities capabilities() const noexcept = 0;

    [[nodiscard]] virtual bool readTelemetry(ICommsBusHal& bus, IPowerStageHal& pwr,
                                             PackTelemetry& out) const = 0;
    [[nodiscard]] virtual std::size_t readEepromImage(ICommsBusHal& bus, uint8_t* buf,
                                                      std::size_t cap) const = 0;
    [[nodiscard]] virtual bool writeSoftLockoutReset(ICommsBusHal& bus) const = 0;
    [[nodiscard]] virtual bool restoreEepromImage(ICommsBusHal& bus, const uint8_t* buf,
                                                  std::size_t len) const = 0;

    [[nodiscard]] virtual uint8_t computeBalanceMask(const PackTelemetry& telemetry,
                                                     Millivolts threshold_mv) const noexcept {
        if (!capabilities().supports_external_balancing || telemetry.cell_count == 0) {
            return 0;
        }
        const Millivolts floor_mv = telemetry.minCell();
        uint8_t mask = 0;
        for (uint8_t i = 0; i < telemetry.cell_count && i < 8; ++i) {
            if ((telemetry.cell_mv[i].value - floor_mv.value) > threshold_mv.value) {
                mask |= static_cast<uint8_t>(1U << i);
            }
        }
        return mask;
    }
};

}  // namespace cellbridge
