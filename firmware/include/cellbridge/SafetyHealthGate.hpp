#pragma once

#include "cellbridge/Types.hpp"

namespace cellbridge {

// Single-Responsibility, Non-Bypassable Li-Ion Safety & EU Product Liability Guard
class SafetyHealthGate final {
public:
    static constexpr Millivolts kMinSafeCellVoltage{2500};
    static constexpr Millivolts kMaxSafeCellVoltage{4250};
    static constexpr Millivolts kMaxRevAPackVoltage{75000};
    static constexpr DeciCelsius kMinSafeTemp{50};   // 5.0 C
    static constexpr DeciCelsius kMaxSafeTemp{450};  // 45.0 C
    static constexpr Millivolts kMaxResetImbalanceMv{350};
    static constexpr int32_t kMaxSafeDvDtMvPerSec{250};  // LEG-4 shorted-cell / abnormal dV/dt cutoff

    [[nodiscard]] SafetyGateDecision evaluateReset(
        const PackTelemetry& telemetry,
        const AdapterDescriptor& adapter,
        const ProtocolCapabilities& caps,
        bool ina226_alert_latched) const noexcept;

    [[nodiscard]] SafetyGateDecision evaluateWakeOrBalance(
        const PackTelemetry& telemetry,
        const AdapterDescriptor& adapter,
        const ProtocolCapabilities& caps,
        bool external_24v_present,
        bool ina226_alert_latched,
        int32_t dv_dt_mv_per_sec = 0) const noexcept;
};

}  // namespace cellbridge
