#include "SerialLink.hpp"

#include <cstring>

namespace cellbridge::adapter {

namespace {
constexpr uint32_t kOpenAfterLastQueryMs = 100U;
}

bool SerialLink::request(const uint8_t* query, std::size_t len) noexcept {
    if (brand_ == nullptr || state_ == PackReplyState::kBusy) { return false; }
    if (len > kQueryMax || !brand_->is_read_query(query, len)) {
        state_ = PackReplyState::kNone;
        return false;
    }
    std::memcpy(query_, query, len);
    query_len_ = len;
    state_ = PackReplyState::kBusy;
    return true;
}

void SerialLink::stop() noexcept {
    phase_ = Phase::kStopped;
    state_ = PackReplyState::kNone;
}

void SerialLink::closePort(PackReplyState state, uint32_t now_ms) noexcept {
    port_->close();
    state_ = state;
    enter(Phase::kClosed, now_ms);
}

void SerialLink::enter(Phase phase, uint32_t now_ms) noexcept {
    phase_ = phase;
    since_ms_ = now_ms;
}

void SerialLink::sendWake(uint32_t now_ms) noexcept {
    --wakes_left_;
    port_->send(brand_->wake, brand_->wake_len);
    enter(Phase::kWaking, now_ms);
}

void SerialLink::checkWake(uint32_t now_ms) noexcept {
    const SoftUart& uart = port_->uart();
    if (uart.sending()) {
        since_ms_ = now_ms;
        return;
    }
    if (brand_->wake_is_echoed && uart.received() > 0U) {
        if (uart.disturbed() || uart.reply()[0] != brand_->wake[0]) {
            closePort(PackReplyState::kNoAnswer, now_ms);
        } else {
            enter(Phase::kSettling, now_ms);
        }
        return;
    }
    if (now_ms - since_ms_ < brand_->wake_pause_ms) { return; }
    if (brand_->wake_is_echoed) {
        closePort(PackReplyState::kNoAnswer, now_ms);
    } else if (wakes_left_ > 0U) {
        sendWake(now_ms);
    } else {
        enter(Phase::kSettling, now_ms);
    }
}

void SerialLink::checkReply(uint32_t now_ms) noexcept {
    const SoftUart& uart = port_->uart();
    if (uart.sending()) {
        since_ms_ = sent_ms_ = now_ms;
        return;
    }
    const bool endless = now_ms - sent_ms_ > brand_->longest_answer_ms;
    if (uart.received() != seen_ && !endless) {
        seen_ = uart.received();
        since_ms_ = now_ms;
        return;
    }
    const uint32_t patience_ms = seen_ > 0U ? brand_->reply_gap_ms
                                 : first_query_ ? brand_->first_answer_ms : brand_->next_answer_ms;
    if (now_ms - since_ms_ < patience_ms && !endless) { return; }
    first_query_ = false;
    state_ = seen_ > 0U && !uart.disturbed() && !endless ? PackReplyState::kReady : PackReplyState::kNoAnswer;
    enter(Phase::kResting, now_ms);
}

void SerialLink::tick(uint32_t now_ms) noexcept {
    const uint32_t waited = now_ms - since_ms_;
    const bool wanted = state_ == PackReplyState::kBusy;
    switch (phase_) {
        case Phase::kStopped:
            enter(Phase::kClosed, now_ms);
            return;
        case Phase::kClosed:
            if (!wanted || waited < brand_->closed_before_open_ms) { return; }
            if (!port_->open(brand_->format)) {
                state_ = PackReplyState::kNoAnswer;
                return;
            }
            wakes_left_ = brand_->wake_repeats;
            first_query_ = true;
            enter(Phase::kIdleBeforeWake, now_ms);
            return;
        case Phase::kIdleBeforeWake:
            if (waited >= brand_->idle_before_wake_ms) { sendWake(now_ms); }
            return;
        case Phase::kWaking:
            checkWake(now_ms);
            return;
        case Phase::kSettling:
            if (waited >= brand_->settle_ms) { enter(Phase::kResting, now_ms - brand_->rest_ms); }
            return;
        case Phase::kResting:
            if (wanted && waited >= brand_->rest_ms) {
                seen_ = 0U;
                port_->send(query_, query_len_);
                enter(Phase::kExchanging, now_ms);
            } else if (!wanted && waited > kOpenAfterLastQueryMs) {
                closePort(state_, now_ms);
            }
            return;
        case Phase::kExchanging:
            checkReply(now_ms);
            return;
    }
}

}  // namespace cellbridge::adapter
