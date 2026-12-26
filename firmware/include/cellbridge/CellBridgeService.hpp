#pragma once

#include "cellbridge/HalInterfaces.hpp"
#include "cellbridge/OledViewModel.hpp"
#include "cellbridge/ProtocolRegistry.hpp"
#include "cellbridge/SafetyHealthGate.hpp"
#include "cellbridge/SnapshotVault.hpp"

namespace cellbridge {

// Dependency-Injected Application Facade (DIP: depends strictly on abstractions)
class CellBridgeService final {
public:
    CellBridgeService(IPowerStageHal& power,
                      ICommsBusHal& comms,
                      ISnapshotStorageHal& storage,
                      IUiHal& ui,
                      const ProtocolRegistry& registry) noexcept;

    [[nodiscard]] OperationResult inspectPack(PackTelemetry& out_telemetry,
                                              AdapterDescriptor& out_adapter);

    [[nodiscard]] OperationResult executeHealthGatedReset(uint32_t snapshot_slot);

    [[nodiscard]] OperationResult executeExternalBalanceStep(Millivolts spread_threshold_mv);

    // Pulse-IR measurement: health-gated 2.0 A / ~5.2 ms hardware-capped load shot.
    // Enforces SafetyHealthGate::kMinPulseIntervalMs between shots (SR2512 bank thermal duty).
    [[nodiscard]] OperationResult executePulseIrTest(uint32_t now_ms);

private:
    IPowerStageHal& power_;
    ICommsBusHal& comms_;
    SnapshotVault vault_;
    IUiHal& ui_;
    const ProtocolRegistry& registry_;
    SafetyHealthGate safety_gate_{};
    uint32_t last_pulse_ms_{0};
    bool pulse_fired_{false};
};

}  // namespace cellbridge
