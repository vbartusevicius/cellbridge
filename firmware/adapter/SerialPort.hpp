#pragma once

#include "SoftUart.hpp"

namespace cellbridge::adapter {

// The serial pins of an adapter. Closed means: nothing is driven into the pack.
class ISerialPort {
public:
    virtual ~ISerialPort() = default;
    // Puts the lines into their idle state. False, with nothing driven: a contact carries a foreign voltage.
    [[nodiscard]] virtual bool open(const SerialFormat& format) = 0;
    virtual void close() = 0;
    virtual void send(const uint8_t* bytes, std::size_t len) = 0;
    [[nodiscard]] virtual const SoftUart& uart() const = 0;
};

}  // namespace cellbridge::adapter
