#include "cellbridge/OledViewModel.hpp"

#include <cstdio>

namespace cellbridge {

OledScreenState OledViewModel::buildScreen(const PackTelemetry& telemetry,
                                           const SafetyGateDecision& gate,
                                           std::string_view protocol_name) noexcept {
    OledScreenState s{};
    std::snprintf(s.line1.data(), s.line1.size(), "%.*s",
                  static_cast<int>(protocol_name.size()), protocol_name.data());
    std::snprintf(s.line2.data(), s.line2.size(), "V:%ld.%02ldV dV:%ldmV",
                  static_cast<long>(telemetry.pack_voltage.value / 1000),
                  static_cast<long>((telemetry.pack_voltage.value % 1000) / 10),
                  static_cast<long>(telemetry.cellSpread().value));
    std::snprintf(s.line3.data(), s.line3.size(), "Min:%ldmV Cyc:%u",
                  static_cast<long>(telemetry.minCell().value),
                  static_cast<unsigned>(telemetry.cycle_count));

    if (!gate.allowed && (gate.reason == SafetyDenialReason::CellUndervoltageDendriteHazard ||
                          gate.reason == SafetyDenialReason::BlownPhysicalFuse ||
                          gate.reason == SafetyDenialReason::HardwareComparatorTripped ||
                          gate.reason == SafetyDenialReason::FlexVoltInterlockNotEngaged)) {
        s.severity = VerdictSeverity::RedHazard;
        s.verdict_led = {220, 20, 20};
        std::snprintf(s.line4.data(), s.line4.size(), "RED: %.*s",
                      static_cast<int>(gate.message.size()), gate.message.data());
    } else if (telemetry.cellSpread().value > 80 || telemetry.soft_locked) {
        s.severity = VerdictSeverity::YellowAttention;
        s.verdict_led = {240, 140, 0};
        std::snprintf(s.line4.data(), s.line4.size(), "%s",
                      telemetry.soft_locked ? "YLW: SOFT LOCKED" : "YLW: BALANCE CELLS");
    } else {
        s.severity = VerdictSeverity::GreenHealthy;
        s.verdict_led = {0, 200, 60};
        std::snprintf(s.line4.data(), s.line4.size(), "GRN: PACK HEALTHY");
    }
    return s;
}

void OledViewModel::renderToUi(const OledScreenState& state, IUiHal& ui, bool external_24v) noexcept {
    ui.renderLines(state.line1.data(), state.line2.data(), state.line3.data(), state.line4.data());
    const RgbColor pwr_led = external_24v ? RgbColor{0, 160, 255} : RgbColor{180, 180, 180};
    const RgbColor mode_led{240, 90, 26};  // CellBridge Signal Orange
    ui.setStatusLeds(pwr_led, mode_led, state.verdict_led);
    if (state.severity == VerdictSeverity::RedHazard) {
        ui.beep(4000, 250);
    }
}

}  // namespace cellbridge
