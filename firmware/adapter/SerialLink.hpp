#pragma once

#include "SerialBrands.hpp"
#include "SerialPort.hpp"

namespace cellbridge::adapter {

enum class PackReplyState : uint8_t { kNone = 0, kBusy = 1, kReady = 2, kNoAnswer = 3 };

// One query at a time to a pack with a serial line: opens the port, wakes the pack, sends, collects the answer, and
// closes the port soon after the last query.
class SerialLink final {
public:
    static constexpr std::size_t kQueryMax = 32U;

    SerialLink(const SerialBrand* brand, ISerialPort* port) noexcept
        : brand_(port == nullptr ? nullptr : brand), port_(port) {}

    [[nodiscard]] bool request(const uint8_t* query, std::size_t len) noexcept;
    void tick(uint32_t now_ms) noexcept;  // every ms
    void stop() noexcept;                 // drops the query and its answer; the owner closes the port

    [[nodiscard]] bool isOpen() const noexcept { return phase_ != Phase::kStopped && phase_ != Phase::kClosed; }
    [[nodiscard]] PackReplyState state() const noexcept { return state_; }
    [[nodiscard]] const uint8_t* reply() const noexcept { return port_->uart().reply(); }
    [[nodiscard]] std::size_t replyLen() const noexcept {
        return state_ == PackReplyState::kReady ? port_->uart().received() : 0U;
    }

private:
    enum class Phase : uint8_t { kStopped, kClosed, kIdleBeforeWake, kWaking, kSettling, kResting, kExchanging };

    void enter(Phase phase, uint32_t now_ms) noexcept;
    void sendWake(uint32_t now_ms) noexcept;
    void checkWake(uint32_t now_ms) noexcept;
    void checkReply(uint32_t now_ms) noexcept;
    void closePort(PackReplyState state, uint32_t now_ms) noexcept;

    const SerialBrand* brand_;
    ISerialPort* port_;
    Phase phase_{Phase::kStopped};
    PackReplyState state_{PackReplyState::kNone};
    uint32_t since_ms_{0U};
    uint32_t sent_ms_{0U};
    bool first_query_{true};
    std::size_t seen_{0U};
    uint8_t wakes_left_{0U};
    uint8_t query_[kQueryMax]{};
    std::size_t query_len_{0U};
};

}  // namespace cellbridge::adapter
