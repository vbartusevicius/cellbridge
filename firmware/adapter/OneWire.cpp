#include "OneWire.hpp"

namespace cellbridge::adapter {

namespace {

// Microseconds. Slower than standard 1-Wire: open-battery-information (ArduinoOBI) found these on real Makita packs.
constexpr uint32_t kIdleWaitUs = 250U;
constexpr uint32_t kResetLowUs = 750U;
constexpr uint32_t kRiseUs = 15U;           // 4.7 kOhm against the clamp and the contact; presence starts later
constexpr uint32_t kPresenceWindowUs = 240U;
constexpr uint32_t kAfterPresenceUs = 800U;
constexpr uint32_t kByteGapUs = 90U;
constexpr uint32_t kWriteOneLowUs = 12U;
constexpr uint32_t kWriteOneHighUs = 120U;
constexpr uint32_t kWriteZeroLowUs = 100U;
constexpr uint32_t kWriteZeroHighUs = 30U;
constexpr uint32_t kReadLowUs = 10U;
constexpr uint32_t kReadSampleUs = 10U;
constexpr uint32_t kReadRestUs = 53U;
constexpr uint32_t kPollUs = 5U;

bool waitForLevel(IOneWireLine& line, bool high, uint32_t limit_us) {
    for (uint32_t waited = 0U; line.isHigh() != high; waited += kPollUs) {
        if (waited >= limit_us) { return false; }
        line.delayUs(kPollUs);
    }
    return true;
}

bool resetFindsPack(IOneWireLine& line) {
    line.release();
    if (!waitForLevel(line, true, kIdleWaitUs)) { return false; }
    line.pullLow();
    line.delayUs(kResetLowUs);
    line.beginTimed();
    line.release();
    line.delayUs(kRiseUs);
    const bool present = waitForLevel(line, false, kPresenceWindowUs);
    line.endTimed();
    line.delayUs(kAfterPresenceUs);
    return present;
}

void writeBit(IOneWireLine& line, bool one) {
    line.beginTimed();
    line.pullLow();
    line.delayUs(one ? kWriteOneLowUs : kWriteZeroLowUs);
    line.release();
    line.endTimed();
    line.delayUs(one ? kWriteOneHighUs : kWriteZeroHighUs);
}

bool readBit(IOneWireLine& line) {
    line.beginTimed();
    line.pullLow();
    line.delayUs(kReadLowUs);
    line.release();
    line.delayUs(kReadSampleUs);
    const bool one = line.isHigh();
    line.endTimed();
    line.delayUs(kReadRestUs);
    return one;
}

}  // namespace

bool oneWireExchange(IOneWireLine& line, const uint8_t* tx, std::size_t tx_len, uint8_t* rx, std::size_t rx_len) {
    if (!resetFindsPack(line)) { return false; }
    for (std::size_t i = 0; i < tx_len; ++i) {
        for (uint8_t bit = 0; bit < 8U; ++bit) { writeBit(line, ((tx[i] >> bit) & 1U) != 0U); }
        line.delayUs(kByteGapUs);
    }
    for (std::size_t i = 0; i < rx_len; ++i) {
        rx[i] = 0U;
        for (uint8_t bit = 0; bit < 8U; ++bit) {
            if (readBit(line)) { rx[i] = static_cast<uint8_t>(rx[i] | (1U << bit)); }
        }
        line.delayUs(kByteGapUs);
    }
    return true;
}

}  // namespace cellbridge::adapter
