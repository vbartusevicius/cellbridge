#include "I2cMailbox.hpp"

namespace cellbridge::adapter {

void I2cMailbox::finishWrite() noexcept {
    if (rx_len_ == 1U) {
        selected_reg_ = rx_[0];
    } else if (rx_len_ > 1U && !rx_overrun_) {
        (void)core_.onWrite(rx_, rx_len_);  // a refused command shows in the telemetry flags
    }
    rx_len_ = 0U;
    rx_overrun_ = false;
}

void I2cMailbox::onAddressed(bool master_reads) noexcept {
    finishWrite();
    if (master_reads) {
        tx_len_ = core_.onRead(selected_reg_, tx_, kTxCapacity);
        tx_pos_ = 0U;
    }
}

void I2cMailbox::onReceived(uint8_t byte) noexcept {
    if (rx_len_ < kRxCapacity) {
        rx_[rx_len_++] = byte;
    } else {
        rx_overrun_ = true;
    }
}

uint8_t I2cMailbox::nextToSend() noexcept { return tx_pos_ < tx_len_ ? tx_[tx_pos_++] : 0xFFU; }

void I2cMailbox::onStop() noexcept { finishWrite(); }

}  // namespace cellbridge::adapter
