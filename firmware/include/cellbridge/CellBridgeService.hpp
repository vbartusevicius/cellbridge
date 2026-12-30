#pragma once

#include "cellbridge/HalInterfaces.hpp"
#include "cellbridge/OledViewModel.hpp"
#include "cellbridge/PulseIrMath.hpp"
#include "cellbridge/ProtocolRegistry.hpp"
#include "cellbridge/SafetyHealthGate.hpp"
#include "cellbridge/SmartAdapterProtocol.hpp"
#include "cellbridge/SnapshotVault.hpp"

namespace cellbridge {

// Every operator-facing power/write action. This enum is the ONLY entry
// vocabulary the console, web UI and button UI may use: each maps to exactly
// one SafetyHealthGate-evaluated path inside CellBridgeService. There is no
// public API that drives an IPowerStageHal output without a gate evaluation.
enum class PowerOp : uint8_t {
    kSoftLockoutReset = 0,  // EEPROM write: pre-write NOR snapshot mandatory
    kExternalBalance,       // adapter bleed FETs
    kPulseIr,               // load shot (V_pack/37.7 Ohm, 555-capped ~5.2 ms)
    kWakePrecharge,         // K1 safe-wake relay + trickle current
};

// Dependency-Injected Application Facade (DIP: depends strictly on abstractions)
class CellBridgeService final {
public:
    // Confirmation window between requestPowerOp() and confirmPowerOp().
    static constexpr uint32_t kConfirmWindowMs{30000};
    // Wake path hard limits. The wake is a bounded pre-charge: it never runs
    // longer than kMaxWakeMs, never starts on a pack already at
    // >= kMaxWakeCellAvg per cell, and cannot be re-armed within
    // kMinWakeRestMs of the previous wake's END (measured from wake_ended_ms_).
    static constexpr uint32_t kMaxWakeMs{10000};
    static constexpr Millivolts kMaxWakeCellAvg{Millivolts{4100}};
    static constexpr uint32_t kMinWakeRestMs{10000};
    // The adapter drops its bleed after 500 ms without I2C traffic and after 30 s without a new mask.
    static constexpr uint32_t kBalanceKeepAliveMs{250};
    static constexpr uint32_t kBalanceRecheckMs{2000};
    // At 10 mA this takes 40 mAh at most from a cell that is measured too high: the taps are not calibrated yet.
    static constexpr uint32_t kMaxBalanceMs{4U * 60U * 60U * 1000U};
    // Adapter NTC mailbox freshness: older than this and the gate refuses.
    static constexpr uint32_t kMaxAdapterTelemetryAgeMs{2000};

    CellBridgeService(IPowerStageHal& power,
                      ICommsBusHal& comms,
                      ISnapshotStorageHal& storage,
                      IUiHal& ui,
                      const ProtocolRegistry& registry) noexcept;

    // Adapter mailbox bridge (NTC temp + cell taps). Must be wired before
    // any power op can pass the gate — without it temp stays UNKNOWN.
    void setAdapterBridge(IAdapterBridge* bridge) noexcept { adapter_bridge_ = bridge; }

    [[nodiscard]] OperationResult inspectPack(PackTelemetry& out_telemetry,
                                              AdapterDescriptor& out_adapter,
                                              uint32_t now_ms);

    // ---- two-step confirmed power path (UI-facing) ------------------------
    // Step 1: arm an operation. No power output is touched. Returns the op
    // name for display. Step 2 (confirmPowerOp) must arrive within
    // kConfirmWindowMs of the arm; anything else or a timeout = refuse.
    [[nodiscard]] bool requestPowerOp(PowerOp op, uint32_t now_ms,
                                      Millivolts arg_mv = Millivolts{0}) noexcept;
    void cancelPowerOp(uint32_t now_ms) noexcept;
    [[nodiscard]] bool hasArmedOp() const noexcept { return armed_; }
    [[nodiscard]] PowerOp armedOp() const noexcept { return armed_op_; }
    [[nodiscard]] OperationResult confirmPowerOp(uint32_t now_ms);

    // Periodic supervisor of wake and balance: call from the UI task every tick (~50 ms).
    // Measures a pack again while it is balanced, and stops at the first refusal, when done or after kMaxBalanceMs.
    // Stops an active wake on timeout, ADC failure, pack reaching the stop
    // voltage, or a latched hardware fault. Idempotent when neither is active.
    void serviceTick(uint32_t now_ms) noexcept;
    [[nodiscard]] bool wakeActive() const noexcept { return wake_active_; }
    [[nodiscard]] bool balanceActive() const noexcept { return balance_active_; }

    // ---- direct gated ops (same gate, same denial reasons) -----------------
    // These are the single implementation used by confirmPowerOp; console
    // commands call them via the two-step path above.
    [[nodiscard]] OperationResult executeHealthGatedReset(uint32_t snapshot_slot, uint32_t now_ms);

    // Starts to level the cells; serviceTick() carries on.
    [[nodiscard]] OperationResult executeExternalBalanceStep(Millivolts spread_threshold_mv, uint32_t now_ms);

    // Pulse-IR measurement: health-gated load shot that measures pack internal
    // resistance from dV/dI during a ~5.2 ms hardware-capped pulse. Pulse current
    // is V_pack/37.7 Ohm (~0.5 A at 18 V, ~1.7 A at 63 V). Enforces
    // SafetyHealthGate::kMinPulseIntervalMs between shots (SR2512 bank thermal duty).
    // On success, last_pulse_ir_ holds the result for LCD/JSON/console display.
    // No health verdict from IR alone: "compare packs of the same type".
    [[nodiscard]] OperationResult executePulseIrTest(uint32_t now_ms);
    [[nodiscard]] PulseIrResult lastPulseIrResult() const noexcept { return last_pulse_ir_; }

    // Safe-wake / pre-charge: health-gated K1 wake path plus current-limited
    // trickle (<=0.73 A) before the contactor closes. Never fires while a
    // pack health check fails; outputs stay off after refusal.
    [[nodiscard]] OperationResult executeWakePrecharge(uint32_t now_ms);

private:
    [[nodiscard]] OperationResult mergeAdapterTelemetry(PackTelemetry& t, uint32_t now_ms);
    [[nodiscard]] SafetyGateDecision evalWakeBalance(
        const PackTelemetry& t, const AdapterDescriptor& a,
        const ProtocolCapabilities& c, uint32_t now_ms);
    [[nodiscard]] SafetyGateDecision evalPulseOrWake(
        const PackTelemetry& t, const AdapterDescriptor& a,
        const ProtocolCapabilities& c, uint32_t now_ms);
    void stopBalance() noexcept;
    void superviseBalance(uint32_t now_ms) noexcept;
    // Drop the wake outputs in the safe order (contactor first, then trickle)
    // and record the end timestamp so the rest window can be enforced.
    void stopWake(uint32_t now_ms) noexcept;

    IPowerStageHal& power_;
    ICommsBusHal& comms_;
    SnapshotVault vault_;
    IUiHal& ui_;
    const ProtocolRegistry& registry_;
    SafetyHealthGate safety_gate_{};
    uint32_t last_pulse_ms_{0};
    uint32_t armed_at_ms_{0};
    Millivolts armed_arg_{Millivolts{0}};
    PowerOp armed_op_{PowerOp::kPulseIr};
    bool armed_{false};
    bool pulse_fired_{false};
    PulseIrResult last_pulse_ir_{};
    IAdapterBridge* adapter_bridge_{nullptr};
    // Wake path state. wake_active_ gates re-entry and the supervisor tick;
    // wake_started_ms_/wake_ended_ms_ bound the run and the post-run rest.
    // wake_stop_pack_mv_ is the pack voltage captured at start: the wake
    // stops as soon as the pack reaches it (catches a pulled/charged pack).
    bool wake_active_{false};
    bool wake_ever_{false};
    uint32_t wake_started_ms_{0};
    uint32_t wake_ended_ms_{0};
    Millivolts wake_stop_pack_mv_{Millivolts{0}};
    bool balance_active_{false};
    uint32_t balance_started_ms_{0};
    uint32_t balance_checked_ms_{0};
    uint32_t balance_kept_alive_ms_{0};
    Millivolts balance_spread_{Millivolts{0}};
    // Last PROVEN adapter NTC reading + pack-V sample for dV/dt. All reset to
    // unproven when the mailbox fails; cached temp only reusable <=2 s.
    int16_t last_temp_deci_c_{0};
    uint8_t last_temp_state_{0};
    uint32_t last_adapter_tel_ms_{0};
    int32_t last_pack_mv_{-1};
    uint32_t last_pack_ms_{0};
    int32_t prev_pack_mv_{-1};
    uint32_t prev_pack_ms_{0};
    bool adapter_tel_ever_read_{false};
    bool pack_prev_valid_{false};
};

}  // namespace cellbridge
