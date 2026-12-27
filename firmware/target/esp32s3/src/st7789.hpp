#pragma once
// Minimal ST7789 240x320 text-mode driver over SPI2 (shared with NOR;
// separate CS). Renders 4 status lines only — no framebuffer, font ROM 8x16.
#include <cstdint>
#include <string_view>

class St7789 {
public:
    static constexpr uint16_t kWidth = 240;
    static constexpr uint16_t kHeight = 320;

    bool init();                        // SPI bus must be initialized first
    void clear();
    void drawTextLine(uint8_t line, std::string_view text); // 4 lines, y=0..3
    void setBacklight(uint8_t duty255);
private:
    void cmd(uint8_t c);
    void data(const uint8_t* d, uint16_t n);
};
