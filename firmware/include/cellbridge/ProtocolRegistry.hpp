#pragma once

#include "cellbridge/IBatteryProtocol.hpp"

#include <array>
#include <cstddef>

namespace cellbridge {

// Fixed-capacity Registry (zero heap allocation — deterministic embedded RAM!)
class ProtocolRegistry final {
public:
    static constexpr std::size_t kMaxProtocols = 16;

    bool registerProtocol(const IBatteryProtocol& protocol) noexcept;
    [[nodiscard]] const IBatteryProtocol* find(VendorId vendor) const noexcept;
    [[nodiscard]] std::size_t count() const noexcept { return count_; }

    static void registerDefaultProtocols(ProtocolRegistry& registry) noexcept;

private:
    std::array<const IBatteryProtocol*, kMaxProtocols> entries_{};
    std::size_t count_{0};
};

}  // namespace cellbridge
