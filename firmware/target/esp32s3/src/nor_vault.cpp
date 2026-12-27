#include "nor_vault.hpp"
#include "cellbridge/PinMap.hpp"
#include "esp_log.h"
#include "esp_rom_gpio.h"
#include "driver/spi_master.h"
#include "driver/gpio.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include <cstring>

static const char* TAG = "nor";
static spi_device_handle_t s_nor;

namespace {
bool xfer(const uint8_t* tx, std::size_t tx_len, uint8_t* rx, std::size_t rx_len) {
    spi_transaction_t t{};
    t.length = tx_len * 8;
    t.rxlength = rx_len * 8;
    t.tx_buffer = tx_len ? tx : nullptr;
    t.rx_buffer = rx_len ? rx : nullptr;
    return spi_device_transmit(s_nor, &t) == ESP_OK;
}
uint8_t cmd1(uint8_t c) { uint8_t r = 0; xfer(&c, 1, &r, 0); return r; }
}  // namespace

bool NorVault::init() {
    spi_device_interface_config_t d{};
    d.clock_speed_hz = 40 * 1000 * 1000;
    d.mode = 0;
    d.spics_io_num = cellbridge::pins::kFlashNcs.gpio;
    d.queue_size = 1;
    if (spi_bus_add_device(SPI2_HOST, &d, &s_nor) != ESP_OK) { return false; }
    const uint8_t rdid = 0x9F;
    uint8_t id[3] = {};
    spi_transaction_t t1{};
    t1.length = 8; t1.tx_buffer = &rdid;
    t1.flags = SPI_TRANS_CS_KEEP_ACTIVE;
    if (spi_device_transmit(s_nor, &t1) != ESP_OK) { return false; }
    spi_transaction_t t2{};
    t2.rxlength = 24; t2.rx_buffer = id;
    if (spi_device_transmit(s_nor, &t2) != ESP_OK) { return false; }
    const uint32_t jedec = (uint32_t(id[0]) << 16) | (uint32_t(id[1]) << 8) | id[2];
    ESP_LOGI(TAG, "JEDEC ID = 0x%06lx (MD25Q128SIG expected)", jedec);
    jedec_ = jedec;
    return jedec != 0 && jedec != 0xFFFFFF;
}

bool NorVault::selfTest() {
    const uint32_t sector = kMaxSlots - 1;
    if (!eraseSector(sector)) { return false; }
    const uint8_t pat[8] = {0xA5, 0x5A, 0xC1, 0x3C, 0xDE, 0xAD, 0xBE, 0xEF};
    const uint32_t addr = sector * kSectorBytes;
    if (!programPage(addr, pat, sizeof(pat))) { return false; }
    uint8_t back[8] = {};
    if (!read(addr, back, sizeof(back))) { return false; }
    const bool ok = memcmp(back, pat, sizeof(pat)) == 0;
    (void)eraseSector(sector);
    return ok;
}

bool NorVault::read(uint32_t addr, uint8_t* out, std::size_t len) const {
    // half-duplex: send 0x03 + addr with CS held, then clock data back
    const uint8_t hdr[4] = {0x03, uint8_t(addr >> 16), uint8_t(addr >> 8), uint8_t(addr)};
    spi_transaction_t t1{};
    t1.length = 32; t1.tx_buffer = hdr;
    t1.flags = SPI_TRANS_CS_KEEP_ACTIVE;
    if (spi_device_transmit(s_nor, &t1) != ESP_OK) { return false; }
    spi_transaction_t t2{};
    t2.rxlength = len * 8; t2.rx_buffer = out;
    return spi_device_transmit(s_nor, &t2) == ESP_OK;
}

bool NorVault::waitReady() {
    for (uint32_t i = 0; i < 500; ++i) {
        uint8_t s = 0xFF;
        const uint8_t c = 0x05;
        spi_transaction_t t1{};
        t1.length = 8; t1.tx_buffer = &c; t1.flags = SPI_TRANS_CS_KEEP_ACTIVE;
        spi_transaction_t t2{};
        t2.rxlength = 8; t2.rx_buffer = &s;
        if (spi_device_transmit(s_nor, &t1) == ESP_OK &&
            spi_device_transmit(s_nor, &t2) == ESP_OK && (s & 0x01) == 0) { return true; }
        vTaskDelay(pdMS_TO_TICKS(1));
    }
    return false;
}

bool NorVault::eraseSector(uint32_t sector) {
    const uint8_t wren = 0x06; cmd1(wren);
    spi_transaction_t t{};
    const uint32_t addr = sector * kSectorBytes;
    const uint8_t se[4] = {0x20, uint8_t(addr >> 16), uint8_t(addr >> 8), uint8_t(addr)};
    t.length = 32; t.tx_buffer = se;
    if (spi_device_transmit(s_nor, &t) != ESP_OK) { return false; }
    return waitReady();
}

bool NorVault::programPage(uint32_t addr, const uint8_t* data, std::size_t len) {
    if (len == 0 || len > 256) { return false; }
    const uint8_t wren = 0x06; cmd1(wren);
    // one CS frame: cmd + 24-bit addr + payload (a split transfer would
    // terminate the command at CS deassert)
    uint8_t buf[4 + 256];
    buf[0] = 0x02; buf[1] = uint8_t(addr >> 16); buf[2] = uint8_t(addr >> 8); buf[3] = uint8_t(addr);
    memcpy(buf + 4, data, len);
    spi_transaction_t t{};
    t.length = (4 + len) * 8; t.tx_buffer = buf;
    if (spi_device_transmit(s_nor, &t) != ESP_OK) { return false; }
    return waitReady();
}
