#pragma once
// Minimal ST7789 text driver over SPI2 (shared with NOR; separate CS), landscape as the case holds the module.
// Renders 4 status lines only — no framebuffer.
#include <cstdint>
#include <string_view>

class St7789 {
public:
    static constexpr uint16_t kWidth = 320;
    static constexpr uint16_t kHeight = 240;

    // The module's datasheet states neither the panel's mounting direction nor its colour polarity.
    struct Mode {
        bool flipped{false};
        bool inverted{true};   // usual for IPS panels
    };

    void setMode(Mode mode);
    bool init();                        // SPI bus must be initialized first
    void clear();
    void drawTextLine(uint8_t line, std::string_view text); // 4 lines, y=0..3
    void setBacklight(uint8_t duty255);
private:
    void cmd(uint8_t c);
    void data(const uint8_t* d, uint16_t n);
};
