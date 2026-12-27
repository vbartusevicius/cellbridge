#include "cellbridge/SafetyHealthGate.hpp"

namespace cellbridge {

namespace {

SafetyGateDecision checkCommonElectricalBounds(const PackTelemetry& telemetry,
                                               const AdapterDescriptor& adapter,
                                               const ProtocolCapabilities& caps,
                                               bool hw_fault_latched) noexcept {
    if (hw_fault_latched) {
        return {false, SafetyDenialReason::HardwareComparatorTripped, "HW fault comparator latched"};
    }
    if (adapter.vendor == VendorId::Unknown || adapter.vendor != telemetry.vendor) {
        return {false, SafetyDenialReason::AdapterMismatchOrMissing, "Adapter ID missing or mismatch"};
    }
    if (telemetry.blown_physical_fuse) {
        return {false, SafetyDenialReason::BlownPhysicalFuse, "Physical chemical/pyro fuse blown"};
    }
    if (telemetry.pack_voltage > SafetyHealthGate::kMaxRevAPackVoltage ||
        telemetry.pack_voltage > adapter.max_voltage) {
        return {false, SafetyDenialReason::PackOvervoltageEnvelope, "Pack voltage exceeds 75V/adapter envelope"};
    }
    if (caps.requires_flexvolt_interlock && !adapter.flexvolt_interlock_engaged) {
        return {false, SafetyDenialReason::FlexVoltInterlockNotEngaged, "FlexVolt slide-switch interlock open"};
    }
    // Proven-input rule: a gate input that was never MEASURED must refuse,
    // never pass on a default/sentinel value.
    if (!telemetry.pack_voltage_known) {
        return {false, SafetyDenialReason::PackVoltageUnknown, "Pack voltage not measured (HV-sense ADC fail)"};
    }
    if (!telemetry.cells_known || telemetry.cell_count == 0) {
        return {false, SafetyDenialReason::CellVoltagesUnknown, "No valid per-cell voltages from pack/adapter"};
    }
    if (telemetry.minCell() < SafetyHealthGate::kMinSafeCellVoltage) {
        return {false, SafetyDenialReason::CellUndervoltageDendriteHazard, "Cell <2.5V: copper-dendrite fire block"};
    }
    if (telemetry.maxCell() > SafetyHealthGate::kMaxSafeCellVoltage) {
        return {false, SafetyDenialReason::CellOvervoltageHazard, "Cell >4.25V overvoltage block"};
    }
    if (telemetry.temp_fault == 3U) {
        return {false, SafetyDenialReason::AdapterTelemetryStale, "Adapter NTC mailbox stale (>2 s): cannot prove temp"};
    }
    if (telemetry.temp_fault != 0U) {
        return {false, SafetyDenialReason::TemperatureSensorFault, "Adapter NTC open/short/absent: cannot prove temp"};
    }
    if (!telemetry.temp_known) {
        return {false, SafetyDenialReason::PackTemperatureUnknown, "No valid pack temperature (adapter NTC missing/stale)"};
    }
    if (telemetry.temp.value < SafetyHealthGate::kMinSafeTemp.value ||
        telemetry.temp.value > SafetyHealthGate::kMaxSafeTemp.value) {
        return {false, SafetyDenialReason::ThermalOutOfRange, "Pack temperature outside 5-45C window"};
    }
    return {true, SafetyDenialReason::Allowed, "Health gate passed"};
}

}  // namespace

SafetyGateDecision SafetyHealthGate::evaluateReset(const PackTelemetry& telemetry,
                                                   const AdapterDescriptor& adapter,
                                                   const ProtocolCapabilities& caps,
                                                   bool hw_fault_latched) const noexcept {
    if (caps.read_only_legal_guard || !caps.supports_soft_lockout_reset || telemetry.read_only_mcu_revision) {
        return {false, SafetyDenialReason::ProtocolReadOnlyOrLegalBlock, "Read-only MCU or legal block"};
    }
    const SafetyGateDecision base = checkCommonElectricalBounds(telemetry, adapter, caps, hw_fault_latched);
    if (!base.allowed) {
        return base;
    }
    if (telemetry.cellSpread() > kMaxResetImbalanceMv) {
        return {false, SafetyDenialReason::CellUndervoltageDendriteHazard, "Cell imbalance >350mV: balance first"};
    }
    return {true, SafetyDenialReason::Allowed, "Health-gated soft reset allowed"};
}

SafetyGateDecision SafetyHealthGate::evaluateWakeOrBalance(const PackTelemetry& telemetry,
                                                           const AdapterDescriptor& adapter,
                                                           const ProtocolCapabilities& caps,
                                                           bool external_24v_present,
                                                           bool ina228_alert_latched,
                                                           int32_t dv_dt_mv_per_sec,
                                                           bool dv_dt_known) const noexcept {
    const SafetyGateDecision base = checkCommonElectricalBounds(telemetry, adapter, caps, ina228_alert_latched);
    if (!base.allowed) {
        return base;
    }
    if (!dv_dt_known) {
        return {false, SafetyDenialReason::RateOfChangeUnknown, "dV/dt unproven: need two fresh voltage samples"};
    }
    if (dv_dt_mv_per_sec > kMaxSafeDvDtMvPerSec || dv_dt_mv_per_sec < -kMaxSafeDvDtMvPerSec) {
        return {false, SafetyDenialReason::CellUndervoltageDendriteHazard, "Abnormal dV/dt: shorted cell abort"};
    }
    // USB-C 5V NEVER back-feeds battery packs; >24V or HV wake requires external 12-24V supply!
    // Contract: caller asserts `external_24v_present` only when ADC_VIN_BUS >= kMinBoostInputMv
    // (10 V) — XL6019 Dmax=90% cannot boost 5 V -> 50.2 V. Base hardware refuses below 10 V.
    if ((telemetry.pack_voltage.value > 24000 || caps.supports_hv_60v_plus) && !external_24v_present) {
        return {false, SafetyDenialReason::ExternalPowerRequiredForHv, "External 12-24V supply required for HV"};
    }
    if (!caps.supports_external_balancing || !adapter.has_cell_balance_taps) {
        return {false, SafetyDenialReason::ProtocolReadOnlyOrLegalBlock, "Pack exposes no external balance taps"};
    }
    return {true, SafetyDenialReason::Allowed, "Safe external balance permitted"};
}

}  // namespace cellbridge
