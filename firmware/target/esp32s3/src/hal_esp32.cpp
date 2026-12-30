// ESP32-S3 HAL implementations. Composition root stays wiring-only.
#include "hal_esp32.hpp"
#include "cellbridge/ButtonLadderDecoder.hpp"

#include "driver/gpio.h"
#include "driver/i2c.h"
#include "esp_timer.h"
#include <cstdint>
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
spi_device_handle_t s_nor;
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
    gpio_set_direction(static_cast<gpio_num_t>(pins::kIna228AlertN.gpio), GPIO_MODE_INPUT);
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
// An adapter holds SCL while it times a pulse on the pack's data line (0.25 ms) or measures. The driver's own limit is
// 0.1 ms. 2^17 periods of the 40 MHz crystal are 3.3 ms.
constexpr int kStretchLimitLog2 = 17;

bool Esp32DockBus::init() {
    i2c_config_t c{};
    c.mode = I2C_MODE_MASTER;
    c.sda_io_num = pins::kDockI2cSda.gpio;
    c.scl_io_num = pins::kDockI2cScl.gpio;
    c.sda_pullup_en = true; c.scl_pullup_en = true;
    c.master.clk_speed = kI2cHz;
    c.clk_flags = I2C_SCLK_SRC_FLAG_FOR_NOMAL;
    return i2c_param_config(kDockPort, &c) == ESP_OK &&
           i2c_driver_install(kDockPort, I2C_MODE_MASTER, 0, 0, 0) == ESP_OK &&
           i2c_set_timeout(kDockPort, kStretchLimitLog2) == ESP_OK;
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
    c.master.clk_speed = 400000;   // INA228 supports fast mode (TI SLYS021)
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
bool Esp32RawI2c::readReg24(uint8_t a, uint8_t reg, int32_t& v) {
    // INA228 24-bit registers: 3 bytes big-endian, 20-bit left-aligned
    // (data in bits [23:4], bits [3:0] = 0). Read 3 bytes, shift right by 4
    // to get the 20-bit value. Sign-extend from bit 19 (SHUNTV is signed;
    // BUSV is unsigned but pack voltages keep bit 19 clear so this is safe).
    uint8_t d[3] = {};
    if (i2c_master_write_read_device(kIntPort, a, &reg, 1, d, 3, pdMS_TO_TICKS(20)) != ESP_OK) { return false; }
    const uint32_t raw = (uint32_t(d[0]) << 16) | (uint32_t(d[1]) << 8) | uint32_t(d[2]);
    int32_t val = static_cast<int32_t>(raw >> 4);  // right-align the 20-bit data
    if (val & 0x00080000) {  // bit 19 set -> sign-extend
        val |= static_cast<int32_t>(0xFFF00000);
    }
    v = val;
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
    if (!ina_ok_) { ESP_LOGE(TAG, "INA228 alert read-back FAILED — pulses refused"); }
    return ina_ok_;
}
Millivolts Esp32PowerStage::readPackVoltage() {
    int mv = 0;
    gpio_set_level(static_cast<gpio_num_t>(pins::kHvSenseEn.gpio), 1);
    vTaskDelay(pdMS_TO_TICKS(2));            // divider settle (BENCH: scope it)
    const bool ok = adcRead(s_adc1, ADC_CHANNEL_3, s_cali_pack, mv);
    gpio_set_level(static_cast<gpio_num_t>(pins::kHvSenseEn.gpio), 0);
    // Released board: HV_DIV_TOP -(R54 30k)- HV_DIV_MID -(R61 30k)-
    // ADC_PACK_V -(R55 2k)- GND, loaded by INA228 ~1 MOhm VBUS input.
    // k = (32k||1M)/(30k + 32k||1M) = 0.50826. ESP ADC sees the full divider
    // (R54 + R61||R55||1M) -> multiplier x31.48 (1/(0.50826*2/32)).
    // Single source of constants: kDivNumerator/kDivDenominator in Ina228.
    constexpr int32_t kEspAdcMultiplier = 3148;  // x31.48 (scaled by 100)
    return Millivolts{ok ? (mv * kEspAdcMultiplier) / 100 : -1};
}
Millivolts Esp32PowerStage::readPackVoltageAccurate() {
    gpio_set_level(static_cast<gpio_num_t>(pins::kHvSenseEn.gpio), 1);
    vTaskDelay(pdMS_TO_TICKS(10));           // divider settle and several 1.08 ms conversions
    const Millivolts v{ina_.readPackVoltageMv()};
    gpio_set_level(static_cast<gpio_num_t>(pins::kHvSenseEn.gpio), 0);
    return v;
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
    return gpio_get_level(static_cast<gpio_num_t>(pins::kIna228AlertN.gpio)) == 0 ||
           const_cast<Ina228&>(ina_).alertLatched();
}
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
IPowerStageHal::PulseIrRaw Esp32PowerStage::runPulseIrSampling() {
    // The TLC555 ends the pulse at 5.17 ms +/-15 %, so only samples finished before 4.3 ms count. Timing comes from
    // esp_timer, not from ticks: a preempted sample is dropped, never averaged in.
    constexpr int64_t kFirstUs = 2500, kLastUs = 4300, kStepUs = 550;
    PulseIrRaw r{};
    if (!ina_ok_) { return r; }
    const auto level = [](uint8_t gpio, uint32_t v) { gpio_set_level(static_cast<gpio_num_t>(gpio), v); };
    struct SenseOff { ~SenseOff() { gpio_set_level(static_cast<gpio_num_t>(pins::kHvSenseEn.gpio), 0); } } sense_off;
    level(pins::kHvSenseEn.gpio, 1);
    vTaskDelay(pdMS_TO_TICKS(10));
    (void)ina_.alertLatched();  // drop a stale latch, it would hold the TLC555 in reset

    int32_t sum = 0, lo = INT32_MAX, hi = INT32_MIN;
    for (int i = 0; i < 8; ++i) {
        int32_t uv = 0;
        vTaskDelay(pdMS_TO_TICKS(2));  // one conversion pair takes 1.08 ms: every reading is a new one
        if (!ina_.readBusMicrovolts(uv)) { return r; }
        sum += uv;
        lo = uv < lo ? uv : lo;
        hi = uv > hi ? uv : hi;
    }
    r.bus_before_uv = sum / 8;
    r.rail_drift_mv = static_cast<int32_t>(static_cast<int64_t>(hi - lo) * Ina228::kDivDenominator / Ina228::kDivNumerator / 1000);

    level(pins::kPulseLoadTrig.gpio, 1);
    const int64_t t0 = esp_timer_get_time();
    const auto wait_until = [t0](int64_t us) { while (esp_timer_get_time() - t0 < us) {} };
    wait_until(1000);
    level(pins::kPulseLoadTrig.gpio, 0);

    int32_t shunt_sum = 0, bus_sum = 0, n = 0;
    for (int64_t at = kFirstUs; at < kLastUs; at += kStepUs) {
        int32_t suv = 0, buv = 0;
        wait_until(at);
        if (!ina_.readShuntMicrovolts(suv) || !ina_.readBusMicrovolts(buv)) { return r; }
        if (esp_timer_get_time() - t0 > kLastUs) { break; }
        shunt_sum += suv;
        bus_sum += buv;
        ++n;
    }
    r.alert_tripped = ina_.alertLatched();
    if (n < 2) { return r; }
    r.shunt_during_uv = shunt_sum / n;
    r.bus_during_uv = bus_sum / n;
    r.read_ok = true;
    return r;
}
void Esp32PowerStage::setBalanceBleedMask(uint8_t) {}  // bleed FETs live on adapter

// ------------------------------------------------------------ comms / EEPROM
bool Esp32CommsBus::readAdapterIdEeprom(AdapterDescriptor& out) {
    uint8_t brand = 0;
    if (!readAdapterBrandCode(dock_, brand)) { return false; }
    out.vendor = static_cast<VendorId>(brand);
    out.hardware_rev = 2;
    return true;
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
    // buzzer removed: GPIO47 is unused (no LEDC channel configured).
    return lcd_.init();
}
void Esp32UiHal::renderLines(std::string_view l1, std::string_view l2,
                             std::string_view l3, std::string_view l4) {
    const std::lock_guard<std::mutex> lock(lcd_mutex_);
    lcd_.drawTextLine(0, l1); lcd_.drawTextLine(1, l2);
    lcd_.drawTextLine(2, l3); lcd_.drawTextLine(3, l4);
}
void Esp32UiHal::setDisplayMode(St7789::Mode mode) {
    const std::lock_guard<std::mutex> lock(lcd_mutex_);
    lcd_.setMode(mode);
    lcd_.clear();  // the mode turns only what is drawn from now on
}
void Esp32UiHal::setStatusLeds(RgbColor a, RgbColor b, RgbColor c) {
    if (!s_rmt) { return; }
    // SK6805 x3 = WS2812 order GRB, 800 kHz
    uint8_t leds[9] = {a.g, a.r, a.b, b.g, b.r, b.b, c.g, c.r, c.b};
    rmt_transmit_config_t t{};
    rmt_transmit(s_rmt, s_rmt_enc, leds, sizeof(leds), &t);
    rmt_tx_wait_all_done(s_rmt, pdMS_TO_TICKS(5));
}
uint8_t Esp32UiHal::pollButton() {
    int mv = 0;
    if (!adcRead(s_adc1, ADC_CHANNEL_0, s_cali_btn, mv)) { return 0; }
    return s_btns.sampleAndDebounce(static_cast<uint16_t>(mv));
}

// ------------------------------------------------------------------- storage
bool Esp32NorSpi::init() {
    if (s_nor != nullptr) { return true; }
    spi_device_interface_config_t d{};
    d.clock_speed_hz = 20 * 1000 * 1000;  // MISO runs through the GPIO matrix
    d.mode = 0;
    d.spics_io_num = pins::kFlashNcs.gpio;
    d.queue_size = 1;
    return spi_bus_add_device(SPI2_HOST, &d, &s_nor) == ESP_OK;
}
bool Esp32NorSpi::exchange(const uint8_t* tx, uint8_t* rx, std::size_t len) {
    if (s_nor == nullptr) { return false; }
    spi_transaction_t t{};
    t.length = len * 8;
    t.tx_buffer = tx;
    t.rx_buffer = rx;
    return spi_device_transmit(s_nor, &t) == ESP_OK;
}
void Esp32NorSpi::delayMs(uint32_t ms) { vTaskDelay(pdMS_TO_TICKS(ms)); }

bool Esp32SnapshotStorage::init() { return spi_.init() && nor_.init(); }
bool Esp32SnapshotStorage::writeSector(uint32_t slot, const uint8_t* d, std::size_t len) {
    return nor_.writeSector(slot, d, len);
}
bool Esp32SnapshotStorage::readSector(uint32_t slot, uint8_t* out, std::size_t len) const {
    if (slot >= NorVault::kMaxSlots) { return false; }
    return nor_.read(slot * NorVault::kSectorBytes, out, len);
}

}  // namespace cellbridge::hal
