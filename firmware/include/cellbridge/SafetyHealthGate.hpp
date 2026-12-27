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
    // XL6019 boost stages (HiKOKI/DeWalt cartridges) cannot start below ~10 V input:
    // Dmax = 90% (XL6019E1 datasheet p5) means 5 V -> 50.2 V needs D ~= 0.92 > 0.90.
    // `external_24v_present` may ONLY be asserted when measured VIN_BUS >= kMinBoostInputMv.
    static constexpr Millivolts kMinBoostInputMv{10000};
    // Pulse-IR hardware monostable fires a ~5.17 ms shot (R28=4.7k x 1uF, 1.1RC).
    // Pulse current is V_pack / 37.7 Ohm (8x SR2512 300R/2W bank + 10 mOhm shunt
    // + fixture): ~0.5 A at 18 V, ~1.7 A at 63 V. The 2.0 A figure is the
    // hardware ALERT limit (25 mV on 10 mOhm shunt), not the nominal current.
    static constexpr Milliamps kPulseCurrentMa{2000};
    static constexpr uint16_t kHardwarePulseDurationMs{5};
    static constexpr uint32_t kMinPulseIntervalMs{30000};

    [[nodiscard]] SafetyGateDecision evaluateReset(
        const PackTelemetry& telemetry,
        const AdapterDescriptor& adapter,
        const ProtocolCapabilities& caps,
        bool ina228_alert_latched) const noexcept;

    [[nodiscard]] SafetyGateDecision evaluateWakeOrBalance(
        const PackTelemetry& telemetry,
        const AdapterDescriptor& adapter,
        const ProtocolCapabilities& caps,
        bool external_24v_present,
        bool ina228_alert_latched,
        int32_t dv_dt_mv_per_sec,
        bool dv_dt_known) const noexcept;
};

}  // namespace cellbridge
