#include "cellbridge/OledViewModel.hpp"

#include "cellbridge/SafetyHealthGate.hpp"

#include <cstdio>

namespace cellbridge {

namespace {

void buildMeasurements(OledScreenState& s, const PackTelemetry& telemetry) noexcept {
    const long volts = static_cast<long>(telemetry.pack_voltage.value / 1000);
    const long hundredths = static_cast<long>((telemetry.pack_voltage.value % 1000) / 10);
    if (!telemetry.cells_known) {
        std::snprintf(s.line2.data(), s.line2.size(), "V:%ld.%02ldV", volts, hundredths);
        std::snprintf(s.line3.data(), s.line3.size(), "Cells: not measured");
        return;
    }
    std::snprintf(s.line2.data(), s.line2.size(), "V:%ld.%02ldV dV:%ldmV", volts, hundredths,
                  static_cast<long>(telemetry.cellSpread().value));
    std::snprintf(s.line3.data(), s.line3.size(), "Min:%ldmV Cyc:%u",
                  static_cast<long>(telemetry.minCell().value),
                  static_cast<unsigned>(telemetry.cycle_count));
}

void buildVerdict(OledScreenState& s, const SafetyGateDecision& gate,
                  const PackTelemetry& telemetry) noexcept {
    if (!gate.allowed && (gate.reason == SafetyDenialReason::CellUndervoltageDendriteHazard ||
                          gate.reason == SafetyDenialReason::BlownPhysicalFuse ||
                          gate.reason == SafetyDenialReason::HardwareComparatorTripped)) {
        s.severity = VerdictSeverity::RedHazard;
        s.verdict_led = {220, 20, 20};
        std::snprintf(s.line4.data(), s.line4.size(), "RED: %.*s",
                      static_cast<int>(gate.message.size()), gate.message.data());
    } else if (telemetry.cells_known && (telemetry.minCell() < SafetyHealthGate::kMinSafeCellVoltage ||
                                         telemetry.maxCell() > SafetyHealthGate::kMaxSafeCellVoltage)) {
        // The gate names another reason first when the pack has no reset.
        s.severity = VerdictSeverity::RedHazard;
        s.verdict_led = {220, 20, 20};
        std::snprintf(s.line4.data(), s.line4.size(), "%s",
                      telemetry.minCell() < SafetyHealthGate::kMinSafeCellVoltage ? "RED: CELL TOO LOW"
                                                                                  : "RED: CELL TOO HIGH");
    } else if (telemetry.blown_physical_fuse) {
        s.severity = VerdictSeverity::RedHazard;
        s.verdict_led = {220, 20, 20};
        std::snprintf(s.line4.data(), s.line4.size(), "RED: FUSE BLOWN");
    } else if (telemetry.pack_answered && (telemetry.soft_locked || telemetry.cell_failure || telemetry.fault_code != 0U)) {
        s.severity = VerdictSeverity::YellowAttention;
        s.verdict_led = {240, 140, 0};
        std::snprintf(s.line4.data(), s.line4.size(), "%s", telemetry.soft_locked ? "YLW: PACK LOCKED" : "YLW: PACK FAULT");
    } else if (!telemetry.cells_known) {
        s.severity = VerdictSeverity::YellowAttention;
        s.verdict_led = {240, 140, 0};
        std::snprintf(s.line4.data(), s.line4.size(), "YLW: VOLTAGE ONLY");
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
}

}  // namespace

OledScreenState OledViewModel::buildScreen(const PackTelemetry& telemetry,
                                           const SafetyGateDecision& gate,
                                           std::string_view protocol_name) noexcept {
    OledScreenState s{};
    std::snprintf(s.line1.data(), s.line1.size(), "%.*s",
                  static_cast<int>(protocol_name.size()), protocol_name.data());
    buildMeasurements(s, telemetry);
    buildVerdict(s, gate, telemetry);
    return s;
}

OledScreenState OledViewModel::buildScreen(const PackTelemetry& telemetry,
                                           const SafetyGateDecision& gate,
                                           std::string_view protocol_name,
                                           const PulseIrResult& ir) noexcept {
    OledScreenState s{};
    std::snprintf(s.line1.data(), s.line1.size(), "%.*s",
                  static_cast<int>(protocol_name.size()), protocol_name.data());
    buildMeasurements(s, telemetry);
    if (ir.valid) {
        // "R 85 mOhm approx. incl. contacts" — rounded to 5 mOhm, "approx."
        // because contacts vary (~+/-15 mOhm real accuracy).
        std::snprintf(s.line3.data(), s.line3.size(), "R:%umO approx.",
                      static_cast<unsigned>(ir.pack_ir_mohm));
    }
    buildVerdict(s, gate, telemetry);
    return s;
}

void OledViewModel::renderToUi(const OledScreenState& state, IUiHal& ui, bool external_24v) noexcept {
    ui.renderLines(state.line1.data(), state.line2.data(), state.line3.data(), state.line4.data());
    const RgbColor pwr_led = external_24v ? RgbColor{0, 160, 255} : RgbColor{180, 180, 180};
    const RgbColor mode_led{240, 90, 26};  // CellBridge Signal Orange
    ui.setStatusLeds(pwr_led, mode_led, state.verdict_led);
}

}  // namespace cellbridge
