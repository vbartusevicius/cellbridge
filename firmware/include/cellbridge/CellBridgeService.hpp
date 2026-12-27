#pragma once

#include "cellbridge/HalInterfaces.hpp"
#include "cellbridge/OledViewModel.hpp"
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
    kPulseIr,               // 2.0 A load shot (555-capped)
    kWakePrecharge,         // K1 safe-wake relay + trickle current
};

// Dependency-Injected Application Facade (DIP: depends strictly on abstractions)
class CellBridgeService final {
public:
    // Confirmation window between requestPowerOp() and confirmPowerOp().
    static constexpr uint32_t kConfirmWindowMs{30000};
    static constexpr uint32_t kMinWakeIntervalMs{1000};
    // Adapter NTC mailbox freshness: older than this and the gate refuses.
    static constexpr uint32_t kMaxAdapterTelemetryAgeMs{2000};

    CellBridgeService(IPowerStageHal& power,
                      ICommsBusHal& comms,
                      ISnapshotStorageHal& storage,
                      IUiHal& ui,
                      const ProtocolRegistry& registry) noexcept;

    // Adapter mailbox bridge (NTC temp + interlock). Must be wired before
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
    void cancelPowerOp() noexcept { armed_ = false; }
    [[nodiscard]] bool hasArmedOp() const noexcept { return armed_; }
    [[nodiscard]] PowerOp armedOp() const noexcept { return armed_op_; }
    [[nodiscard]] OperationResult confirmPowerOp(uint32_t now_ms);

    // ---- direct gated ops (same gate, same denial reasons) -----------------
    // These are the single implementation used by confirmPowerOp; console
    // commands call them via the two-step path above.
    [[nodiscard]] OperationResult executeHealthGatedReset(uint32_t snapshot_slot, uint32_t now_ms);

    [[nodiscard]] OperationResult executeExternalBalanceStep(Millivolts spread_threshold_mv, uint32_t now_ms);

    // Pulse-IR measurement: health-gated 2.0 A / ~5.2 ms hardware-capped load shot.
    // Enforces SafetyHealthGate::kMinPulseIntervalMs between shots (SR2512 bank thermal duty).
    [[nodiscard]] OperationResult executePulseIrTest(uint32_t now_ms);

    // Safe-wake / pre-charge: health-gated K1 wake path plus current-limited
    // trickle (<=0.73 A) before the contactor closes. Never fires while a
    // pack health check fails; outputs stay off after refusal.
    [[nodiscard]] OperationResult executeWakePrecharge(uint32_t now_ms);

private:
    [[nodiscard]] OperationResult mergeAdapterTelemetry(PackTelemetry& t, uint32_t now_ms);
    [[nodiscard]] SafetyGateDecision evalWakeBalance(
        const PackTelemetry& t, const AdapterDescriptor& a,
        const ProtocolCapabilities& c, uint32_t now_ms);

    IPowerStageHal& power_;
    ICommsBusHal& comms_;
    SnapshotVault vault_;
    IUiHal& ui_;
    const ProtocolRegistry& registry_;
    SafetyHealthGate safety_gate_{};
    uint32_t last_pulse_ms_{0};
    uint32_t last_wake_ms_{0};
    uint32_t armed_at_ms_{0};
    Millivolts armed_arg_{Millivolts{0}};
    PowerOp armed_op_{PowerOp::kPulseIr};
    bool armed_{false};
    bool pulse_fired_{false};
    bool wake_fired_{false};
    IAdapterBridge* adapter_bridge_{nullptr};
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
