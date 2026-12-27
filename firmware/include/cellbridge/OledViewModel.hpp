#pragma once

#include "cellbridge/HalInterfaces.hpp"
#include "cellbridge/PulseIrMath.hpp"
#include "cellbridge/Types.hpp"

#include <array>
#include <string_view>

namespace cellbridge {

struct OledScreenState {
    VerdictSeverity severity{VerdictSeverity::GreenHealthy};
    std::array<char, 24> line1{};
    std::array<char, 24> line2{};
    std::array<char, 24> line3{};
    std::array<char, 24> line4{};
    RgbColor verdict_led{0, 180, 60};
};

// Pure hardware-independent UI presenter (MVVM — zero display driver coupling!)
class OledViewModel final {
public:
    [[nodiscard]] static OledScreenState buildScreen(
        const PackTelemetry& telemetry,
        const SafetyGateDecision& gate,
        std::string_view protocol_name) noexcept;

    // Overload that also shows the last pulse-IR result on line 3.
    [[nodiscard]] static OledScreenState buildScreen(
        const PackTelemetry& telemetry,
        const SafetyGateDecision& gate,
        std::string_view protocol_name,
        const PulseIrResult& ir) noexcept;

    static void renderToUi(const OledScreenState& state, IUiHal& ui, bool external_24v) noexcept;
};

}  // namespace cellbridge
