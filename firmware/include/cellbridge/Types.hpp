#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <string_view>

namespace cellbridge {

// Strongly-typed physical units (eliminates Primitive Obsession code smell)
struct Millivolts {
    int32_t value{0};
    constexpr bool operator==(Millivolts o) const noexcept { return value == o.value; }
    constexpr bool operator<(Millivolts o) const noexcept { return value < o.value; }
    constexpr bool operator<=(Millivolts o) const noexcept { return value <= o.value; }
    constexpr bool operator>(Millivolts o) const noexcept { return value > o.value; }
    constexpr bool operator>=(Millivolts o) const noexcept { return value >= o.value; }
};

struct Milliamps {
    int32_t value{0};
};

struct DeciCelsius {
    int16_t value{0};  // no invented ambient: valid only when temp_known is set
};

struct Milliohms {
    uint16_t value{0};
};

enum class VendorId : uint8_t {
    Unknown = 0,
    MakitaLxt18V = 1,
    MilwaukeeM18 = 2,
    HikokiMultiVolt = 3,
    DewaltXrFlexVolt = 4,
    BoschPro18V = 5,
    MakitaXgt40V = 6,
    DysonV6ToV8 = 7,
    Ego56V = 8,
    HiltiNuronReadOnly = 9,
};

enum class VerdictSeverity : uint8_t {
    GreenHealthy = 0,
    YellowAttention = 1,
    RedHazard = 2,
};

enum class SafetyDenialReason : uint8_t {
    Allowed = 0,
    CellUndervoltageDendriteHazard,
    CellOvervoltageHazard,
    ThermalOutOfRange,
    PackOvervoltageEnvelope,
    AdapterMismatchOrMissing,
    ExternalPowerRequiredForHv = 7,  // the web UI and console print the number; 6 was the FlexVolt interlock
    HardwareComparatorTripped,
    BlownPhysicalFuse,
    ProtocolReadOnlyOrLegalBlock,
    SnapshotVaultWriteFailed,
    PulseCooldownActive,
    ConfirmationRequired,
    PackTemperatureUnknown,     // no valid adapter NTC reading (missing/stale)
    TemperatureSensorFault,     // adapter NTC reports open or short circuit
    PackVoltageUnknown,         // base HV-sense ADC could not measure pack V
    CellVoltagesUnknown,        // no valid per-cell readings from the pack
    AdapterTelemetryStale,      // mailbox data older than the freshness window
    RateOfChangeUnknown,        // dV/dt cannot be proven (need 2 fresh samples)
    WakePackAlreadyCharged,     // pack already at >= 4.10 V/cell average: wake not needed
    WakeAlreadyActive,          // a wake is already running: refuse the new one
    PulseIrRailUnstable,        // VBUS drift > 10 mV before the pulse
    PulseIrCrossCheckFailed,    // INA228 and ESP pack ADC disagree > 5 %
    WakeBypassesPackProtection, // the current would flow past the switch inside the pack
};

struct ProtocolCapabilities {
    bool supports_digital_telemetry{false};
    bool supports_external_balancing{false};
    bool supports_soft_lockout_reset{false};
    bool supports_hv_60v_plus{false};
    bool read_only_legal_guard{false};
    bool wake_bypasses_protection{false};
};

struct AdapterDescriptor {
    VendorId vendor{VendorId::Unknown};
    uint8_t hardware_rev{1};
    Millivolts max_voltage{Millivolts{25000}};
    bool has_cell_balance_taps{false};
    uint64_t ds28e07_uid{0};
};

struct PackTelemetry {
    static constexpr std::size_t kMaxCells = 15;

    VendorId vendor{VendorId::Unknown};
    std::array<Millivolts, kMaxCells> cell_mv{};
    uint8_t cell_count{0};
    Millivolts pack_voltage{Millivolts{0}};
    Milliohms pack_ir{Milliohms{0}};
    DeciCelsius temp{DeciCelsius{0}};
    // Gate inputs must be PROVEN, never invented: a field only counts when its
    // *_known flag is set by a successful measurement. Flags default false.
    bool pack_voltage_known{false};
    bool cells_known{false};
    bool temp_known{false};
    uint8_t temp_fault{0};  // 0=none 1=open 2=short 3=absent (adapter NTC)
    uint16_t cycle_count{0};
    uint16_t fault_code{0};
    bool soft_locked{false};
    bool blown_physical_fuse{false};
    bool read_only_mcu_revision{false};
    bool output_off{false};  // the pack holds its output off until its switch is operated
    std::string_view model_hint{"UNKNOWN"};

    [[nodiscard]] Millivolts minCell() const noexcept {
        if (cell_count == 0) {
            return Millivolts{0};
        }
        Millivolts m = cell_mv[0];
        for (uint8_t i = 1; i < cell_count && i < kMaxCells; ++i) {
            if (cell_mv[i] < m) {
                m = cell_mv[i];
            }
        }
        return m;
    }

    [[nodiscard]] Millivolts maxCell() const noexcept {
        if (cell_count == 0) {
            return Millivolts{0};
        }
        Millivolts m = cell_mv[0];
        for (uint8_t i = 1; i < cell_count && i < kMaxCells; ++i) {
            if (cell_mv[i] > m) {
                m = cell_mv[i];
            }
        }
        return m;
    }

    [[nodiscard]] Millivolts cellSpread() const noexcept {
        return Millivolts{maxCell().value - minCell().value};
    }
};

struct SafetyGateDecision {
    bool allowed{false};
    SafetyDenialReason reason{SafetyDenialReason::AdapterMismatchOrMissing};
    std::string_view message{"Unverified"};
};

struct OperationResult {
    bool ok{false};
    SafetyDenialReason reason{SafetyDenialReason::Allowed};
    uint32_t snapshot_crc32{0};
    std::string_view summary{"OK"};
};

}  // namespace cellbridge
