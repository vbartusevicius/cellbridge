// ESP32-S3 HAL implementations. Composition root stays wiring-only.
#include "hal_esp32.hpp"
#include "cellbridge/ButtonLadderDecoder.hpp"

#include "driver/gpio.h"
#include "driver/i2c.h"
#include "driver/ledc.h"
#include "driver/spi_master.h"
#include "driver/rmt_tx.h"
#include "esp_adc/adc_oneshot.h"
#include "esp_adc/adc_cali.h"
#include "esp_adc/adc_cali_scheme.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include <cstring>

namespace cellbridge::hal {
namespace {

constexpr i2c_port_t kDockPort  = I2C_NUM_1;
constexpr i2c_port_t kIntPort   = I2C_NUM_0;
constexpr uint32_t   kI2cHz     = 100000;  // contract: dock bus 100 kHz
adc_oneshot_unit_handle_t s_adc1;
adc_cali_handle_t s_cali_pack;
adc_cali_handle_t s_cali_vin;
adc_cali_handle_t s_cali_btn;
ButtonLadderDecoder s_btns;
rmt_channel_handle_t s_rmt;
rmt_encoder_handle_t s_rmt_enc;
const char* TAG = "hal";

esp_err_t gpioOut(int pin, int level) {
    gpio_set_level(static_cast<gpio_num_t>(pin), level);
    gpio_config_t c{};
    c.pin_bit_mask = 1ULL << pin;
    c.mode = GPIO_MODE_OUTPUT;
    return gpio_config(&c);
}

void allPowerOutputsOff() {
    // ORDER MATTERS (contract): every power output off before anything else.
    gpioOut(pins::kPulseLoadTrig.gpio, 0);
    gpioOut(pins::kHvWakeRelay.gpio, 0);
    gpioOut(pins::kWakeCcEn.gpio, 0);
    gpioOut(pins::kHvSenseEn.gpio, 0);
    gpioOut(pins::kAdapterVbusEn.gpio, 0);
    gpioOut(pins::kAdapter3v3En.gpio, 0);
    // Contract: NRST/BOOT0 idle HIGH-IMPEDANCE — only driven during the
    // AN4221 bootloader entry/exit sequence. Never latch them at boot.
    gpio_set_direction(static_cast<gpio_num_t>(pins::kAdapterBoot0.gpio), GPIO_MODE_INPUT);
    gpio_set_direction(static_cast<gpio_num_t>(pins::kAdapterNrst.gpio), GPIO_MODE_INPUT);
    gpio_set_direction(static_cast<gpio_num_t>(pins::kAdapterIntN.gpio), GPIO_MODE_INPUT);
    gpio_set_direction(static_cast<gpio_num_t>(pins::kIna226AlertN.gpio), GPIO_MODE_INPUT);
}

bool adcRead(adc_oneshot_unit_handle_t u, adc_channel_t ch, adc_cali_handle_t cal, int& mv) {
    int raw = 0;
    if (adc_oneshot_read(u, ch, &raw) != ESP_OK) { return false; }
    return adc_cali_raw_to_voltage(cal, raw, &mv) == ESP_OK;
}

adc_cali_handle_t makeCali(adc_unit_t unit, adc_atten_t atten) {
    adc_cali_curve_fitting_config_t c{};
    c.unit_id = unit; c.atten = atten; c.bitwidth = ADC_BITWIDTH_12;
    adc_cali_handle_t h = nullptr;
    if (adc_cali_create_scheme_curve_fitting(&c, &h) != ESP_OK) { return nullptr; }
    return h;
}
}  // namespace

void forceOutputsOffEarly() { allPowerOutputsOff(); }  // called from app_main first

// ---------------------------------------------------------------- dock I2C1
bool Esp32DockBus::init() {
    i2c_config_t c{};
    c.mode = I2C_MODE_MASTER;
    c.sda_io_num = pins::kDockI2cSda.gpio;
    c.scl_io_num = pins::kDockI2cScl.gpio;
    c.sda_pullup_en = true; c.scl_pullup_en = true;
    c.master.clk_speed = kI2cHz;
    c.clk_flags = I2C_SCLK_SRC_FLAG_FOR_NOMAL;
    return i2c_param_config(kDockPort, &c) == ESP_OK &&
           i2c_driver_install(kDockPort, I2C_MODE_MASTER, 0, 0, 0) == ESP_OK;
}
bool Esp32DockBus::write(uint8_t a, const uint8_t* d, std::size_t n) {
    return i2c_master_write_to_device(kDockPort, a, d, n, pdMS_TO_TICKS(50)) == ESP_OK;
}
bool Esp32DockBus::read(uint8_t a, uint8_t* o, std::size_t n) {
    return i2c_master_read_from_device(kDockPort, a, o, n, pdMS_TO_TICKS(50)) == ESP_OK;
}
bool Esp32DockBus::writeRead(uint8_t a, const uint8_t* t, std::size_t tn,
                             uint8_t* r, std::size_t rn) {
    return i2c_master_write_read_device(kDockPort, a, t, tn, r, rn, pdMS_TO_TICKS(50)) == ESP_OK;
}
// Contract: NRST/BOOT0 idle high-impedance. assert -> driven output,
// release -> input again (adapter's own pulls hold the idle state).
void Esp32DockBus::setAdapterReset(bool low) {
    const gpio_num_t p = static_cast<gpio_num_t>(pins::kAdapterNrst.gpio);
    if (low) { gpio_set_level(p, 0); gpio_set_direction(p, GPIO_MODE_OUTPUT); }
    else     { gpio_set_direction(p, GPIO_MODE_INPUT); }
}
void Esp32DockBus::setAdapterBoot0(bool hi) {
    const gpio_num_t p = static_cast<gpio_num_t>(pins::kAdapterBoot0.gpio);
    if (hi) { gpio_set_level(p, 1); gpio_set_direction(p, GPIO_MODE_OUTPUT); }
    else    { gpio_set_direction(p, GPIO_MODE_INPUT); }
}
void Esp32DockBus::setAdapter3v3(bool en)    { gpio_set_level(static_cast<gpio_num_t>(pins::kAdapter3v3En.gpio), en); }
void Esp32DockBus::setAdapterVbus(bool en)   { gpio_set_level(static_cast<gpio_num_t>(pins::kAdapterVbusEn.gpio), en); }
void Esp32DockBus::delayMs(uint32_t ms)      { vTaskDelay(pdMS_TO_TICKS(ms)); }

// ------------------------------------------------------------- internal I2C0
bool Esp32RawI2c::init() {
    i2c_config_t c{};
    c.mode = I2C_MODE_MASTER;
    c.sda_io_num = pins::kInternalI2cSda.gpio;
    c.scl_io_num = pins::kInternalI2cScl.gpio;
    c.sda_pullup_en = true; c.scl_pullup_en = true;
    c.master.clk_speed = 400000;   // INA226 supports fast mode (DS table 6.5)
    return i2c_param_config(kIntPort, &c) == ESP_OK &&
           i2c_driver_install(kIntPort, I2C_MODE_MASTER, 0, 0, 0) == ESP_OK;
}
bool Esp32RawI2c::writeReg16(uint8_t a, uint8_t reg, uint16_t v) {
    const uint8_t d[3] = {reg, uint8_t(v >> 8), uint8_t(v)};
    return i2c_master_write_to_device(kIntPort, a, d, 3, pdMS_TO_TICKS(20)) == ESP_OK;
}
bool Esp32RawI2c::readReg16(uint8_t a, uint8_t reg, uint16_t& v) {
    uint8_t d[2] = {};
    if (i2c_master_write_read_device(kIntPort, a, &reg, 1, d, 2, pdMS_TO_TICKS(20)) != ESP_OK) { return false; }
    v = (uint16_t(d[0]) << 8) | d[1];
    return true;
}

// ---------------------------------------------------------------- power stage
bool Esp32PowerStage::init() {
    // ADC1 ch3 (GPIO4) pack V via divider, ch4 (GPIO5) VIN_BUS, ch0 (GPIO1) buttons
    adc_oneshot_unit_init_cfg_t u1{};
    u1.unit_id = ADC_UNIT_1; u1.ulp_mode = ADC_ULP_MODE_DISABLE;
    if (adc_oneshot_new_unit(&u1, &s_adc1) != ESP_OK) { return false; }
    adc_oneshot_chan_cfg_t ch{};
    ch.atten = ADC_ATTEN_DB_12; ch.bitwidth = ADC_BITWIDTH_12;
    adc_oneshot_config_channel(s_adc1, ADC_CHANNEL_3, &ch);   // GPIO4
    adc_oneshot_config_channel(s_adc1, ADC_CHANNEL_4, &ch);   // GPIO5
    adc_oneshot_config_channel(s_adc1, ADC_CHANNEL_0, &ch);   // GPIO1
    s_cali_pack = makeCali(ADC_UNIT_1, ADC_ATTEN_DB_12);
    s_cali_vin  = s_cali_pack;
    s_cali_btn  = s_cali_pack;
    ina_ok_ = ina_.initAndVerifyAlert();
    if (!ina_ok_) { ESP_LOGE(TAG, "INA226 alert read-back FAILED — pulses refused"); }
    return ina_ok_;
}
Millivolts Esp32PowerStage::readPackVoltage() {
    int mv = 0;
    gpio_set_level(static_cast<gpio_num_t>(pins::kHvSenseEn.gpio), 1);
    vTaskDelay(pdMS_TO_TICKS(2));            // divider settle (BENCH: scope it)
    const bool ok = adcRead(s_adc1, ADC_CHANNEL_3, s_cali_pack, mv);
    gpio_set_level(static_cast<gpio_num_t>(pins::kHvSenseEn.gpio), 0);
    // Released board: HV_DIV_TOP -(R54 150k)- HV_DIV_MID -(R61 150k)-
    // ADC_PACK_V -(R55 10k)- GND  =>  x31  (70 V -> 2.26 V)
    return Millivolts{ok ? mv * 31 : -1};    // <0 = unmeasured, gate refuses
}
Milliamps Esp32PowerStage::readPackCurrent() {
    return Milliamps{ina_.shuntCurrentMa()};
}
bool Esp32PowerStage::isExternal24VPresent() const {
    int mv = 0;  // VIN_BUS divider R4=100k/R5=10k -> x11 (pad-checked); >=10 V = barrel live
    if (!adcRead(s_adc1, ADC_CHANNEL_4, s_cali_vin, mv)) { return false; }
    return mv * 11 >= 10000;
}
bool Esp32PowerStage::isHardwareFaultLatched() const {
    return gpio_get_level(static_cast<gpio_num_t>(pins::kIna226AlertN.gpio)) == 0 ||
           const_cast<Ina226&>(ina_).alertLatched();
}
bool Esp32PowerStage::isFlexVoltInterlockClosed() const { return true; } // adapter-local
void Esp32PowerStage::setHvContactor(bool en) {
    gpio_set_level(static_cast<gpio_num_t>(pins::kHvWakeRelay.gpio), en);
}
void Esp32PowerStage::setWakeTrickleCurrent(bool en) {
    gpio_set_level(static_cast<gpio_num_t>(pins::kWakeCcEn.gpio), en);
}
void Esp32PowerStage::runLoadPulse(Milliamps, uint16_t) {
    if (!ina_ok_) { return; }                // refuse without verified alert path
    // HW monostable (TLC555) hard-caps the window at ~5.17 ms regardless of
    // what we do here; software asks for one trigger edge only.
    gpio_set_level(static_cast<gpio_num_t>(pins::kPulseLoadTrig.gpio), 1);
    vTaskDelay(pdMS_TO_TICKS(1));
    gpio_set_level(static_cast<gpio_num_t>(pins::kPulseLoadTrig.gpio), 0);
}
void Esp32PowerStage::setBalanceBleedMask(uint8_t) {}  // bleed FETs live on adapter

// ------------------------------------------------------------ comms / EEPROM
bool Esp32CommsBus::readAdapterIdEeprom(AdapterDescriptor& out) {
    // Contract §dock: brand EEPROM M24C02 at 0x50..0x54, byte0 = brand code.
    for (uint8_t a = 0x50; a <= 0x54; ++a) {
        uint8_t brand = 0;
        if (!dock_.writeRead(a, (const uint8_t*)"", 0, &brand, 1)) { continue; }
        out.vendor = static_cast<VendorId>(brand);
        out.hardware_rev = 2;
        return true;
    }
    return false;
}

// ------------------------------------------------------------------------ UI
bool Esp32UiHal::init() {
    // SK6805 data on GPIO48 via RMT @800 kHz bit-bang clock (1.25 us/bit)
    rmt_tx_channel_config_t rc{};
    rc.gpio_num = static_cast<gpio_num_t>(pins::kRgbLedData.gpio);
    rc.clk_src = RMT_CLK_SRC_DEFAULT;
    rc.resolution_hz = 40000000;               // 25 ns ticks
    rc.mem_block_symbols = 64;
    rc.trans_queue_depth = 2;
    if (rmt_new_tx_channel(&rc, &s_rmt) == ESP_OK) {
        rmt_bytes_encoder_config_t bc{};
        bc.bit0.level0 = 1; bc.bit0.duration0 = 8;   // T0H 0.4us
        bc.bit0.level1 = 0; bc.bit0.duration1 = 16;  // T0L 0.85us
        bc.bit1.level0 = 1; bc.bit1.duration0 = 16;  // T1H 0.8us
        bc.bit1.level1 = 0; bc.bit1.duration1 = 8;   // T1L 0.45us
        bc.flags.msb_first = 1;
        rmt_new_bytes_encoder(&bc, &s_rmt_enc);
        rmt_enable(s_rmt);
    }
    // buzzer PWM: LEDC timer1/channel1 on BUZZER_PWM (through Q11 driver FET)
    ledc_timer_config_t bt{};
    bt.speed_mode = LEDC_LOW_SPEED_MODE; bt.duty_resolution = LEDC_TIMER_8_BIT;
    bt.timer_num = LEDC_TIMER_1; bt.freq_hz = 2730; bt.clk_cfg = LEDC_AUTO_CLK;
    ledc_timer_config(&bt);
    ledc_channel_config_t bc{};
    bc.gpio_num = pins::kBuzzerPwm.gpio; bc.speed_mode = LEDC_LOW_SPEED_MODE;
    bc.channel = LEDC_CHANNEL_1; bc.timer_sel = LEDC_TIMER_1; bc.duty = 0;
    ledc_channel_config(&bc);
    return lcd_.init();
}
void Esp32UiHal::renderLines(std::string_view l1, std::string_view l2,
                             std::string_view l3, std::string_view l4) {
    lcd_.drawTextLine(0, l1); lcd_.drawTextLine(1, l2);
    lcd_.drawTextLine(2, l3); lcd_.drawTextLine(3, l4);
}
void Esp32UiHal::setStatusLeds(RgbColor a, RgbColor b, RgbColor c) {
    if (!s_rmt) { return; }
    // SK6805 x3 = WS2812 order GRB, 800 kHz
    uint8_t leds[9] = {a.g, a.r, a.b, b.g, b.r, b.b, c.g, c.r, c.b};
    rmt_transmit_config_t t{};
    rmt_transmit(s_rmt, s_rmt_enc, leds, sizeof(leds), &t);
    rmt_tx_wait_all_done(s_rmt, pdMS_TO_TICKS(5));
}
void Esp32UiHal::beep(uint16_t freq_hz, uint16_t duration_ms) {
    ledc_set_freq(LEDC_LOW_SPEED_MODE, LEDC_TIMER_1, freq_hz ? freq_hz : 2000);
    ledc_set_duty(LEDC_LOW_SPEED_MODE, LEDC_CHANNEL_1, 128);
    ledc_update_duty(LEDC_LOW_SPEED_MODE, LEDC_CHANNEL_1);
    vTaskDelay(pdMS_TO_TICKS(duration_ms));
    ledc_set_duty(LEDC_LOW_SPEED_MODE, LEDC_CHANNEL_1, 0);
    ledc_update_duty(LEDC_LOW_SPEED_MODE, LEDC_CHANNEL_1);
}
uint8_t Esp32UiHal::pollButton() {
    int mv = 0;
    if (!adcRead(s_adc1, ADC_CHANNEL_0, s_cali_btn, mv)) { return 0; }
    return s_btns.sampleAndDebounce(static_cast<uint16_t>(mv));
}

// ------------------------------------------------------------------- storage
bool Esp32SnapshotStorage::init() { return nor_.init(); }
bool Esp32SnapshotStorage::writeSector(uint32_t slot, const uint8_t* d, std::size_t len) {
    if (slot >= NorVault::kMaxSlots || len > NorVault::kSectorBytes) { return false; }
    if (!nor_.eraseSector(slot)) { return false; }
    const uint32_t base = slot * NorVault::kSectorBytes;
    for (std::size_t off = 0; off < len; off += 256) {
        const std::size_t n = (len - off > 256) ? 256 : len - off;
        if (!nor_.programPage(base + off, d + off, n)) { return false; }
    }
    return true;
}
bool Esp32SnapshotStorage::readSector(uint32_t slot, uint8_t* out, std::size_t len) const {
    if (slot >= NorVault::kMaxSlots) { return false; }
    return nor_.read(slot * NorVault::kSectorBytes, out, len);
}

}  // namespace cellbridge::hal
