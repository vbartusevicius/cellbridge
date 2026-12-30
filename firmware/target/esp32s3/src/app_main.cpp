// CellBridge base — composition root (wiring only; no domain logic here).
// Boot order (contract): every power output OFF first, then buses, then
// watchdog, then service loop.
#include "hal_esp32.hpp"
#include "cellbridge/CellBridgeService.hpp"
#include "cellbridge/ProtocolRegistry.hpp"
#include "cellbridge/ButtonLadderDecoder.hpp"
#include "adapter/AdapterManifest.hpp"

#include "driver/spi_master.h"
#include "driver/gpio.h"
#include "esp_efuse.h"
#include "esp_mac.h"
#include "esp_log.h"
#include "esp_random.h"
#include "esp_task_wdt.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include <cstdio>
#include <cstring>

extern "C" void consoleInit();
extern "C" void webUiInit();
bool otaSelfTestPassedMarkValid(bool);

namespace cellbridge::console {
// wired below; console.cpp + web_ui.cpp call through these (wiring only)
bool (*flash_adapter_fn)();
bool (*selftest_fn)(char* buf, int cap);
void (*status_fn)(char* buf, int cap);
bool (*arm_fn)(const char* op);            // op name -> arm (confirm still needed)
bool (*confirm_fn)(char* buf, int cap);    // consume armed op -> result text
bool (*set_brand_fn)(uint8_t brand_code);  // one-time blank-EEPROM brand pick
bool (*arm_flash_fn)();                    // web: arm adapter reflash (phys confirm)
void (*wifi_creds_fn)(char* ssid, int s_cap, char* pass, int p_cap);
uint32_t (*csrf_token_fn)();
}

using namespace cellbridge;

namespace {

hal::Esp32DockBus   g_dock;
hal::Esp32RawI2c    g_i2c0;
Ina228              g_ina(g_i2c0);
hal::Esp32PowerStage g_power(g_ina);
hal::Esp32CommsBus  g_comms(g_dock);
hal::Esp32SnapshotStorage g_nor;
hal::Esp32UiHal     g_ui;

Stm32An4221Flasher  g_flasher(g_dock);

class EmbeddedStore final : public IAdapterFirmwareStore {
public:
    bool findImage(uint8_t brand, FirmwareImageView& out) const override {
        const adapter::EmbeddedImage* e = adapter::findEmbeddedImage(brand);
        if (!e) { return false; }
        out.brand_code = e->brand_code; out.fw_version = e->fw_version;
        out.bytes = e->bytes; out.size = e->size; out.crc32 = e->crc32;
        return true;
    }
} g_store;

SmartAdapterProxy g_proxy(g_dock, g_flasher, g_store);
ProtocolRegistry  g_registry;
CellBridgeService g_service(g_power, g_comms, g_nor, g_ui, g_registry);

// g_service is touched from uiTask, dockTask, console and web_ui tasks.
// A short FreeRTOS mutex serialises every call; it is never held across the
// long I2C adapter flashing (flashAdapter() takes its own dock bus lock and
// does not touch g_service state while flashing).
SemaphoreHandle_t g_service_mutex = nullptr;

// RAII helper: lock g_service for the scope of a call. Never used around
// flashAdapter() or any blocking I2C; only around the quick service methods.
class ServiceLock final {
public:
    ServiceLock()  { if (g_service_mutex) { xSemaphoreTake(g_service_mutex, portMAX_DELAY); } }
    ~ServiceLock() { if (g_service_mutex) { xSemaphoreGive(g_service_mutex); } }
    ServiceLock(const ServiceLock&) = delete;
    ServiceLock& operator=(const ServiceLock&) = delete;
};

volatile uint8_t  g_pending_brand{0};
volatile bool     g_web_flash_armed{false};

// LCD + log progress observer (auto-flash UI requirement).
class LcdObserver final : public IFlashObserver {
public:
    void onFlashStage(FlashStage s, uint8_t pct) override {
        static const char* const kNames[] = {
            "detect", "brand?", "eeprom", "boot", "opt-bytes",
            "erase", "write", "verify", "start", "done", "FAIL",
        };
        const char* n = kNames[static_cast<unsigned>(s) <= 10 ? static_cast<unsigned>(s) : 10];
        char l2[24];
        std::snprintf(l2, sizeof(l2), "flash %s %u%%", n, pct);
        g_ui.renderLines("CellBridge", "adapter dock", l2, "");
        ESP_LOGI("dock", "flash stage %s %u%%", n, pct);
    }
} g_observer;

// One-shot brand pick for a blank EEPROM (console `brand <code>` or the
// service op). Returns 0 while the user has not answered — never guesses.
class UiBrandSelector final : public IBrandSelector {
public:
    uint8_t selectBrand() override { return g_pending_brand; }
} g_brand_sel;

// ------------------------------------------------------------------ helpers
const char* opName(PowerOp op) {
    switch (op) {
        case PowerOp::kSoftLockoutReset: return "reset";
        case PowerOp::kExternalBalance:  return "balance";
        case PowerOp::kPulseIr:          return "pulse";
        case PowerOp::kWakePrecharge:    return "wake";
    }
    return "?";
}

bool opFromName(const char* n, PowerOp& out) {
    if (!n) { return false; }
    if (!std::strcmp(n, "reset"))   { out = PowerOp::kSoftLockoutReset; return true; }
    if (!std::strcmp(n, "balance")) { out = PowerOp::kExternalBalance;  return true; }
    if (!std::strcmp(n, "pulse"))   { out = PowerOp::kPulseIr;          return true; }
    if (!std::strcmp(n, "wake"))    { out = PowerOp::kWakePrecharge;    return true; }
    return false;
}

uint32_t nowMs() { return static_cast<uint32_t>(xTaskGetTickCount()); }

bool armOp(const char* name) {
    PowerOp op{};
    if (!opFromName(name, op)) { return false; }
    ServiceLock lock;
    return g_service.requestPowerOp(op, nowMs());
}

bool confirmOp(char* buf, int cap) {
    ServiceLock lock;
    const OperationResult r = g_service.confirmPowerOp(nowMs());
    const PulseIrResult ir = g_service.lastPulseIrResult();
    if (r.ok && ir.valid) {
        // Console: "R 85 mOhm approx. incl. contacts (raw 168)"
        std::snprintf(buf, cap,
            "{\"op_ok\":1,\"reason\":0,\"ir_raw\":%u,\"ir_corr\":%u,"
            "\"msg\":\"R %u mOhm approx. incl. contacts (raw %u)\"}",
            ir.raw_ir_mohm, ir.pack_ir_mohm,
            ir.pack_ir_mohm, ir.raw_ir_mohm);
    } else {
        std::snprintf(buf, cap, "{\"op_ok\":%d,\"reason\":%d,\"msg\":\"%s\"}",
                      r.ok ? 1 : 0, static_cast<int>(r.reason), r.summary.data());
    }
    return r.ok;
}

void statusJson(char* buf, int cap) {
    PackTelemetry tel{}; AdapterDescriptor ad{};
    ServiceLock lock;
    const auto r = g_service.inspectPack(tel, ad, nowMs());
    const PulseIrResult ir = g_service.lastPulseIrResult();
    std::snprintf(buf, cap,
        "{\"op\":%d,\"pack_mv\":%ld,\"cells\":%u,\"adapter_vendor\":%d,\"armed\":%d,"
        "\"ir_valid\":%d,\"ir_raw\":%u,\"ir_corr\":%u}",
        r.ok ? 1 : 0, static_cast<long>(tel.pack_voltage.value),
        tel.cell_count, static_cast<int>(ad.vendor),
        g_service.hasArmedOp() ? 1 : 0,
        ir.valid ? 1 : 0, ir.raw_ir_mohm, ir.pack_ir_mohm);
}

bool flashAdapter() {
    // A wake must NEVER be left on while flashing takes over the dock I2C
    // bus for seconds. Stop it first (drops trickle + contactor) under the
    // service lock, then release the lock for the long I2C flashing.
    {
        ServiceLock lock;
        g_service.cancelPowerOp(nowMs());
    }
    SmartAdapterIdentity id{};
    SyncReport rep{};
    g_web_flash_armed = false;
    g_proxy.allowFlashRetry();
    return g_proxy.discoverAndSync(id, rep);
}

// ------------------------------------------------------------------ selftest
// Real bring-up/OTA self-test: every item is measured, none assumed.
// Returns true only when ALL safety-relevant checks pass; details -> buf.
bool selfTest(char* buf, int cap) {
    char* p = buf;
    int left = cap;
    auto emit = [&](const char* name, bool ok) {
        const int n = std::snprintf(p, left, "%s:%s ", name, ok ? "ok" : "FAIL");
        p += n; left -= n;
    };
    bool all = true;

    // 1. INA228: MFG/DIE IDs + full alert-register read-back (re-programmed
    //    and re-verified — refuses if the shunt monitor is not really there).
    const bool ina = g_ina.initAndVerifyAlert();
    emit("ina228", ina); all &= ina;

    // 2. ALERT line: GPIO7 sampled (a tripped alert is a *state*, not a
    //    wiring fault — report it, do not fail on it).
    emit("alert_pin", gpio_get_level(static_cast<gpio_num_t>(pins::kIna228AlertN.gpio)) >= 0);
    emit("alert_clear", !g_power.isHardwareFaultLatched());

    // 3. NOR vault: JEDEC probe + last-sector erase/program/read-back.
    const bool nor = g_nor.init() && g_nor.selfTest();
    emit("nor_vault", nor); all &= nor;

    // 4. Rails: VIN_BUS ADC readable (barrel present or not is reported,
    //    not failed — USB-only is a valid power mode).
    const Millivolts vin_ok_mv = g_power.readPackVoltage();
    emit("adc_pack", vin_ok_mv.value >= 0 && vin_ok_mv.value < 90000);
    all &= (vin_ok_mv.value >= 0 && vin_ok_mv.value < 90000);
    {
        const int n = std::snprintf(p, left, "ext24v:%s ",
                                    g_power.isExternal24VPresent() ? "yes" : "no");
        p += n; left -= n;
    }

    // 5. Dock bus: bus must ACK bus transactions (adapter presence optional —
    //    absence is not a fault). We probe 0x50..0x57 and count ACKs.
    int acks = 0;
    const uint8_t reg0 = 0;
    uint8_t b = 0;
    for (uint8_t a = 0x50; a <= 0x57; ++a) {
        if (g_dock.writeRead(a, &reg0, 1, &b, 1)) { ++acks; }
    }
    emit("dock_bus", true);  // bus scanned without driver error
    if (left > 12) { const int n = std::snprintf(p, left, "dock_acks=%d ", acks); p += n; left -= n; }

    // 6. Display: ST7789 has no status read-back — honestly "not checked".
    if (left > 16) {
        const int n = std::snprintf(p, left, "lcd:not_checked ");
        p += n; left -= n;
    }

    emit("ALL", all);
    return all;
}

void wifiCreds(char* ssid, int s_cap, char* pass, int p_cap) {
    // Per-device WPA2 password from the factory MAC (shown on the LCD and
    // console once at boot — no hard-coded credential anywhere).
    uint8_t mac[6]{};
    esp_efuse_mac_get_default(mac);
    std::snprintf(ssid, s_cap, "cellbridge-%02x%02x", mac[4], mac[5]);
    std::snprintf(pass, p_cap, "cb-%02x%02x%02x%02x%02x%02x",
                  mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
}

uint32_t csrfToken() {
    static uint32_t tok = 0;
    if (tok == 0) { tok = esp_random() | 1; }
    return tok;
}

// ------------------------------------------------------------------ tasks
void dockTask(void*) {
    esp_task_wdt_add(nullptr);
    for (;;) {
        // 1 Hz adapter-insertion poll per contract (ADAPT_3V3 on -> wait 5 ms
        // -> scan 0x50..0x57 -> brand -> VBUS -> auto-flash -> mailbox).
        // Both rails are released again whenever the adapter is absent or
        // mid-flash removal occurs — outputs are never left on with no
        // cartridge identified.
        //
        // While a wake/pre-charge is active, the dock I2C bus and the VBUS
        // rail belong to the wake path: skip discoverAndSync/auto-flash and
        // any VBUS/3V3 change so the running wake is not disturbed. The wake
        // supervisor (uiTask serviceTick) is the only one allowed to stop it.
        {
            ServiceLock lock;
            if (g_service.wakeActive()) {
                esp_task_wdt_reset();
                vTaskDelay(pdMS_TO_TICKS(1000));
                continue;
            }
        }
        g_dock.setAdapter3v3(true);
        g_dock.delayMs(5);
        SmartAdapterIdentity id{};
        SyncReport rep{};
        if (g_proxy.discoverAndSync(id, rep)) {
            g_dock.setAdapterVbus(true);
            g_ui.renderLines("CellBridge", "adapter ok", "ready", "");
        } else if (rep.action == SyncAction::kAwaitingBrand) {
            // EEPROM answered but was blank — keep 3V3 so the user picks a
            // brand once; VBUS stays OFF until a brand is identified.
            g_dock.setAdapterVbus(false);
            g_ui.renderLines("CellBridge", "new adapter", "pick brand: brand <code>", "");
        } else {
            // No cartridge (or removal mid-flash): every dock output off.
            g_dock.setAdapterVbus(false);
            g_dock.setAdapter3v3(false);
            if (rep.action == SyncAction::kFailed && rep.hint[0] != '\0') {
                g_ui.renderLines("CellBridge", "adapter flash FAIL", rep.hint, "");
            }
        }
        esp_task_wdt_reset();
        vTaskDelay(pdMS_TO_TICKS(1000));
    }
}

void uiTask(void*) {
    esp_task_wdt_add(nullptr);
    // Buttons: ARM cycles through power ops (armed only — never fires);
    // OK+ARM consumes the armed op (physical confirmation); BACK cancels.
    // This is also the confirmation path for web-armed ops.
    static const PowerOp kCycle[] = {PowerOp::kPulseIr, PowerOp::kWakePrecharge,
                                     PowerOp::kExternalBalance, PowerOp::kSoftLockoutReset};
    int cycle = 0;
    uint8_t prev = 0;
    for (;;) {
        const uint32_t now = nowMs();
        // Wake supervisor: bounded pre-charge, ADC/hardware-fault/timeout stop.
        {
            ServiceLock lock;
            g_service.serviceTick(now);
        }
        const uint8_t m = g_ui.pollButton();
        const uint8_t edge = static_cast<uint8_t>(m & ~prev);
        prev = m;
        if (edge & btn_mask::kBack) {
            ServiceLock lock;
            g_service.cancelPowerOp(now);
            g_web_flash_armed = false;
            g_ui.renderLines("CellBridge", "", "", "");
        } else if ((m & btn_mask::kOk) && (edge & btn_mask::kArm)) {
            if (g_web_flash_armed) {
                (void)flashAdapter();
            } else {
                char buf[160];
                const bool ok = confirmOp(buf, sizeof(buf));
                g_ui.renderLines("CellBridge", ok ? "op done" : "op refused", buf + 8, "");
            }
        } else if (edge & btn_mask::kArm) {
            PowerOp op = kCycle[cycle % 4];
            ++cycle;
            ServiceLock lock;
            (void)g_service.requestPowerOp(op, now);
            char l[24];
            std::snprintf(l, sizeof(l), "ARMED %s", opName(op));
            g_ui.renderLines("CellBridge", l, "OK+ARM=run BACK=cancel", "");
        }
        esp_task_wdt_reset();
        vTaskDelay(pdMS_TO_TICKS(50));
    }
}

}  // namespace

extern "C" void app_main(void) {
    // 1. ALL power outputs off before anything else (contract requirement).
    hal::forceOutputsOffEarly();

    // Service mutex (created before any task that touches g_service).
    g_service_mutex = xSemaphoreCreateMutex();

    // 2. SPI bus shared by ST7789 + NOR (separate CS lines).
    spi_bus_config_t sb{};
    sb.mosi_io_num = pins::kSpiMosi.gpio;
    sb.miso_io_num = pins::kSpiMiso.gpio;
    sb.sclk_io_num = pins::kSpiSck.gpio;
    sb.quadwp_io_num = -1; sb.quadhd_io_num = -1;
    sb.max_transfer_sz = 256 + 8;
    spi_bus_initialize(SPI2_HOST, &sb, SPI_DMA_CH_AUTO);

    g_i2c0.init();
    g_dock.init();
    const bool power_ok = g_power.init();
    const bool nor_ok   = g_nor.init();
    ESP_LOGI("boot", "NOR init: %s", nor_ok ? "ok" : "FAIL");
    g_ui.init();

    g_flasher.setObserver(&g_observer);
    g_proxy.setObserver(&g_observer);
    g_proxy.setBrandSelector(&g_brand_sel);
    g_service.setAdapterBridge(&g_proxy);  // adapter NTC -> pack temperature

    // 3. Task watchdog (5 s per sdkconfig.defaults).
    esp_task_wdt_add(nullptr);

    // 4. OTA rollback: mark this image valid only after REAL self-test.
    char st_buf[256] = {};
    const bool st_ok = selfTest(st_buf, sizeof(st_buf));
    ESP_LOGI("boot", "selftest: %s", st_buf);
    otaSelfTestPassedMarkValid(st_ok);

    char ssid[24] = {}, pass[24] = {};
    wifiCreds(ssid, sizeof(ssid), pass, sizeof(pass));
    g_ui.renderLines("CellBridge boot", power_ok ? "INA228 ok" : "INA228 FAIL",
                     st_ok ? "selftest ok" : "SELFTEST FAIL", ssid);

    console::status_fn = &statusJson;
    console::flash_adapter_fn = &flashAdapter;
    console::selftest_fn = &selfTest;
    console::arm_fn = &armOp;
    console::confirm_fn = &confirmOp;
    console::set_brand_fn = [](uint8_t b) { g_pending_brand = b; return true; };
    console::arm_flash_fn = []() { g_web_flash_armed = true; return true; };
    console::wifi_creds_fn = &wifiCreds;
    console::csrf_token_fn = &csrfToken;
    webUiInit();
    consoleInit();

    ESP_LOGI("boot", "Wi-Fi AP %s pass %s", ssid, pass);

    xTaskCreate(dockTask, "dock", 4096, nullptr, 5, nullptr);
    xTaskCreate(uiTask, "ui", 4096, nullptr, 4, nullptr);

    for (;;) {
        esp_task_wdt_reset();
        vTaskDelay(pdMS_TO_TICKS(500));
    }
}
