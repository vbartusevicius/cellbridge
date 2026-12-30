#pragma once

#include <cstddef>
#include <cstdint>

namespace cellbridge::adapter {

// The open-drain data contact of a 1-Wire pack.
class IOneWireLine {
public:
    virtual ~IOneWireLine() = default;
    virtual void pullLow() = 0;
    virtual void release() = 0;
    [[nodiscard]] virtual bool isHigh() const = 0;
    virtual void delayUs(uint32_t us) = 0;
    // No interrupt may stretch what happens between these two.
    virtual void beginTimed() = 0;
    virtual void endTimed() = 0;
};

// One exchange: reset, wait for the pack's presence pulse, send tx, read rx_len bytes. False: no pack answered.
[[nodiscard]] bool oneWireExchange(IOneWireLine& line, const uint8_t* tx, std::size_t tx_len,
                                   uint8_t* rx, std::size_t rx_len);

}  // namespace cellbridge::adapter
