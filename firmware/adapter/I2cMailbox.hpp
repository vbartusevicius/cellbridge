#pragma once

#include <cstddef>
#include <cstdint>

#include "AdapterCore.hpp"

namespace cellbridge::adapter {

// Byte level of the dock mailbox, driven by the I2C interrupt of the target. The base reads a register with
// START-write(reg)-REPEATED START-read, so the reply must be ready when the read address arrives: there is no STOP
// between the two.
class I2cMailbox final {
public:
    explicit I2cMailbox(AdapterCore& core) noexcept : core_(core) {}

    void onAddressed(bool master_reads) noexcept;
    void onReceived(uint8_t byte) noexcept;
    [[nodiscard]] uint8_t nextToSend() noexcept;
    void onStop() noexcept;

private:
    void finishWrite() noexcept;

    static constexpr std::size_t kRxCapacity = 40U;
    static constexpr std::size_t kTxCapacity = 40U;

    AdapterCore& core_;
    uint8_t rx_[kRxCapacity]{};
    uint8_t tx_[kTxCapacity]{};
    std::size_t rx_len_{0U};
    std::size_t tx_len_{0U};
    std::size_t tx_pos_{0U};
    uint8_t selected_reg_{reg::kIdentity};
    bool rx_overrun_{false};
};

}  // namespace cellbridge::adapter
