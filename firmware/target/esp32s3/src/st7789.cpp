// ST7789 init + 3x5-font text rows (scaled 4x => 16x20 px/char).
// SPI2 shared with NOR flash: separate CS + device handle.
// Backlight = LEDC PWM on LCD_BL_PWM.
#include "st7789.hpp"
#include "font3x5.hpp"
#include "cellbridge/PinMap.hpp"
#include "driver/spi_master.h"
#include "driver/ledc.h"
#include "driver/gpio.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include <cstring>

using cellbridge::pins::kLcdCsN;
using cellbridge::pins::kLcdDc;
using cellbridge::pins::kLcdRstN;
using cellbridge::pins::kLcdBlPwm;

static spi_device_handle_t s_lcd;
static constexpr uint8_t kScale = 4;            // 3x5 -> 12x20, one more column between characters
static constexpr uint8_t kMaxLineChars = St7789::kWidth / (4 * kScale);
static constexpr uint8_t kAllColumns[4] = {0, 0, uint8_t((St7789::kWidth - 1) >> 8), uint8_t(St7789::kWidth - 1)};

void St7789::cmd(uint8_t c) {
    gpio_set_level(static_cast<gpio_num_t>(kLcdDc.gpio), 0);
    spi_transaction_t t{}; t.length = 8; t.tx_buffer = &c;
    spi_device_transmit(s_lcd, &t);
}
void St7789::data(const uint8_t* d, uint16_t n) {
    if (!n) return;
    gpio_set_level(static_cast<gpio_num_t>(kLcdDc.gpio), 1);
    spi_transaction_t t{}; t.length = n * 8; t.tx_buffer = d;
    spi_device_transmit(s_lcd, &t);
}

bool St7789::init() {
    gpio_config_t o{};
    o.pin_bit_mask = (1ULL << kLcdDc.gpio) | (1ULL << kLcdRstN.gpio) | (1ULL << kLcdBlPwm.gpio);
    o.mode = GPIO_MODE_OUTPUT;
    gpio_config(&o);
    gpio_set_level(static_cast<gpio_num_t>(kLcdRstN.gpio), 0);
    vTaskDelay(pdMS_TO_TICKS(10));
    gpio_set_level(static_cast<gpio_num_t>(kLcdRstN.gpio), 1);
    vTaskDelay(pdMS_TO_TICKS(120));

    spi_device_interface_config_t d{};
    d.clock_speed_hz = 40 * 1000 * 1000;
    d.mode = 0;
    d.spics_io_num = kLcdCsN.gpio;
    d.queue_size = 2;
    if (spi_bus_add_device(SPI2_HOST, &d, &s_lcd) != ESP_OK) { return false; }

    cmd(0x01); vTaskDelay(pdMS_TO_TICKS(120));  // SWRESET
    cmd(0x11); vTaskDelay(pdMS_TO_TICKS(120));  // SLPOUT
    cmd(0x3A); const uint8_t rgb565 = 0x55; data(&rgb565, 1);  // COLMOD
    setMode(Mode{});
    cmd(0x29);                                   // DISPON

    ledc_timer_config_t lt{};
    lt.speed_mode = LEDC_LOW_SPEED_MODE;
    lt.duty_resolution = LEDC_TIMER_8_BIT;
    lt.timer_num = LEDC_TIMER_0;
    lt.freq_hz = 5000;
    lt.clk_cfg = LEDC_AUTO_CLK;
    ledc_timer_config(&lt);
    ledc_channel_config_t lc{};
    lc.gpio_num = kLcdBlPwm.gpio;
    lc.speed_mode = LEDC_LOW_SPEED_MODE;
    lc.channel = LEDC_CHANNEL_0;
    lc.timer_sel = LEDC_TIMER_0;
    lc.duty = 200;
    ledc_channel_config(&lc);
    clear();
    setBacklight(200);
    return true;
}

void St7789::setMode(Mode mode) {
    constexpr uint8_t kMirrorRows = 0x80, kMirrorColumns = 0x40, kSwapRowsAndColumns = 0x20;
    cmd(0x36);
    const uint8_t madctl = kSwapRowsAndColumns | (mode.flipped ? kMirrorRows : kMirrorColumns);
    data(&madctl, 1);
    cmd(mode.inverted ? 0x21 : 0x20);  // INVON / INVOFF
}

void St7789::clear() {
    cmd(0x2A); data(kAllColumns, 4);
    cmd(0x2B); const uint8_t row[4] = {0, 0, 0, uint8_t(kHeight - 1)}; data(row, 4);
    cmd(0x2C);
    const uint8_t black[64] = {};
    for (uint32_t i = 0; i < (uint32_t{kWidth} * kHeight * 2u) / 64; ++i) { data(black, 64); }
}

void St7789::drawTextLine(uint8_t line, std::string_view text) {
    if (line > 3) return;
    const uint16_t y0 = 20 + line * 40;          // 40 px rows, 4 lines
    cmd(0x2A); data(kAllColumns, 4);
    cmd(0x2B); const uint8_t row[4] = {uint8_t(y0 >> 8), uint8_t(y0),
                                     uint8_t((y0 + 5 * kScale - 1) >> 8),
                                     uint8_t(y0 + 5 * kScale - 1)};
    data(row, 4);
    cmd(0x2C);
    // build one text row: kWidth px * 5 font rows * kScale vertically
    static uint8_t px[kWidth * 2 * 5];           // white text on black; too large for a task stack
    memset(px, 0, sizeof(px));
    for (uint8_t ci = 0; ci < kMaxLineChars && ci < text.size(); ++ci) {
        const uint8_t* g = glyph3x5(text[ci]);
        for (uint8_t r = 0; r < 5; ++r) {
            for (uint8_t b = 0; b < 3; ++b) {
                if (g[r] & (1U << (2 - b))) {
                    const uint16_t x0 = (ci * 4 + b) * kScale;
                    const uint16_t o = (r * kWidth + x0) * 2;
                    for (uint8_t s = 0; s < kScale; ++s) { px[o + s * 2] = 0xFF; px[o + s * 2 + 1] = 0xFF; }
                }
            }
        }
    }
    // emit each font row kScale times (line buffer reuse per row band)
    for (uint8_t r = 0; r < 5; ++r) {
        const uint8_t* band = px + r * kWidth * 2;
        for (uint8_t s = 0; s < kScale; ++s) { data(band, kWidth * 2); }
    }
}

void St7789::setBacklight(uint8_t duty) {
    ledc_set_duty(LEDC_LOW_SPEED_MODE, LEDC_CHANNEL_0, duty);
    ledc_update_duty(LEDC_LOW_SPEED_MODE, LEDC_CHANNEL_0);
}
