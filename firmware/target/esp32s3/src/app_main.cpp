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
#include "nvs.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include <atomic>
#include <cstdio>
#include <cstring>
#include <optional>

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
bool (*set_display_fn)(bool flipped, bool inverted);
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
hal::Esp32CommsBus g_comms(g_dock, g_proxy);
ProtocolRegistry  g_registry;
CellBridgeService g_service(g_power, g_comms, g_nor, g_ui, g_registry);

// g_service is touched from uiTask, dockTask, console and web_ui tasks.
// A FreeRTOS mutex serialises every call. Reading a Makita pack holds it for about half a second; it is never held
// across the long I2C adapter flashing, which holds the dock mutex instead.
SemaphoreHandle_t g_service_mutex = nullptr;
// Held by whoever switches the adapter's power, reset and boot lines: the
// 1 Hz dock poll, or a flash asked for on the console or the buttons.
SemaphoreHandle_t g_dock_mutex = nullptr;

class MutexLock final {
public:
    explicit MutexLock(SemaphoreHandle_t mutex, TickType_t wait = portMAX_DELAY)
        : mutex_(mutex), held_(xSemaphoreTake(mutex, wait) == pdTRUE) {}
    ~MutexLock() { if (held_) { xSemaphoreGive(mutex_); } }
    MutexLock(const MutexLock&) = delete;
    MutexLock& operator=(const MutexLock&) = delete;
    [[nodiscard]] bool held() const { return held_; }
private:
    SemaphoreHandle_t mutex_;
    bool held_;
};

// Never used around flashAdapter().
class ServiceLock final {
public:
    ServiceLock() {
        // Reading a HiKOKI pack takes up to 5 s, as long as the task watchdog allows a waiting task.
        constexpr int kPatientSeconds = 10;
        for (int i = 0; i < kPatientSeconds; ++i) {
            if (xSemaphoreTake(g_service_mutex, pdMS_TO_TICKS(1000)) == pdTRUE) { return; }
            if (esp_task_wdt_status(nullptr) == ESP_OK) { esp_task_wdt_reset(); }
        }
        xSemaphoreTake(g_service_mutex, portMAX_DELAY);
    }
    ~ServiceLock() { xSemaphoreGive(g_service_mutex); }
    ServiceLock(const ServiceLock&) = delete;
    ServiceLock& operator=(const ServiceLock&) = delete;
};

std::atomic<uint8_t> g_pending_brand{0};
std::atomic<bool>    g_brand_wanted{false};   // a blank adapter is docked and waits for `brand <code>`
volatile bool     g_web_flash_armed{false};

// LCD + log progress observer (auto-flash UI requirement).
class LcdObserver final : public IFlashObserver {
public:
    void onFlashStage(FlashStage s, uint8_t pct) override {
        if (esp_task_wdt_status(nullptr) == ESP_OK) { esp_task_wdt_reset(); }  // three attempts outlast the watchdog
        const bool passed_by_every_poll =
            s == FlashStage::kDetect || s == FlashStage::kDone || s == FlashStage::kAwaitingBrandSel;
        if (passed_by_every_poll) { return; }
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
    uint8_t selectBrand() override { return g_pending_brand.exchange(0); }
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

void appendPackJson(const PackTelemetry& tel, char* buf, int cap) {
    int at = static_cast<int>(std::strlen(buf)) - 1;  // over the closing brace
    const auto add = [&](const char* format, auto... values) {
        if (at < cap) { at += std::snprintf(buf + at, static_cast<std::size_t>(cap - at), format, values...); }
    };
    if (tel.cells_known) {
        for (uint8_t i = 0; i < tel.cell_count; ++i) {
            add(i == 0U ? ",\"cell_mv\":[%ld" : ",%ld", static_cast<long>(tel.cell_mv[i].value));
        }
        add("%s", "]");
    }
    if (tel.temp_known) { add(",\"temp_c\":%.1f", tel.temp.value / 10.0); }
    if (tel.pack_answered) {
        add(",\"model\":\"%s\",\"charges\":%u,\"locked\":%d,\"fault\":%u,\"cell_failure\":%d", tel.model.data(),
            tel.cycle_count, tel.soft_locked ? 1 : 0, tel.fault_code, tel.cell_failure ? 1 : 0);
    }
    add("%s", "}");
}

void statusJson(char* buf, int cap) {
    PackTelemetry tel{}; AdapterDescriptor ad{};
    ServiceLock lock;
    const auto r = g_service.inspectPack(tel, ad, nowMs());
    const PulseIrResult ir = g_service.lastPulseIrResult();
    std::snprintf(buf, cap,
        "{\"op\":%d,\"msg\":\"%s\",\"ina228\":\"%s\",\"flash_id\":\"%06lx\",\"ina_mv\":%ld,"
        "\"pack_mv\":%ld,\"cells\":%u,\"adapter_vendor\":%d,\"armed\":%d,\"balancing\":%d,"
        "\"ir_valid\":%d,\"ir_raw\":%u,\"ir_corr\":%u}",
        r.ok ? 1 : 0, r.summary.data(), g_power.alertPathVerified() ? "ok" : "FAIL",
        static_cast<unsigned long>(g_nor.jedecId()),
        static_cast<long>(g_power.readPackVoltageAccurate().value), static_cast<long>(tel.pack_voltage.value),
        tel.cell_count, static_cast<int>(ad.vendor),
        g_service.hasArmedOp() ? 1 : 0, g_service.balanceActive() ? 1 : 0,
        ir.valid ? 1 : 0, ir.raw_ir_mohm, ir.pack_ir_mohm);
    appendPackJson(tel, buf, cap);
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
    const MutexLock dock(g_dock_mutex, pdMS_TO_TICKS(3000));  // shorter than the 5 s task watchdog
    if (!dock.held()) { return false; }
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

    {
    ServiceLock lock;
        // 1. INA228: MFG/DIE IDs + full alert-register read-back (re-programmed
        //    and re-verified — refuses if the shunt monitor is not really there).
        const bool ina = g_ina.initAndVerifyAlert();
        emit("ina228", ina); all &= ina;

        // 2. ALERT line: GPIO7 sampled (a tripped alert is a *state*, not a
        //    wiring fault — report it, do not fail on it).
        emit("alert_pin", gpio_get_level(static_cast<gpio_num_t>(pins::kIna228AlertN.gpio)) >= 0);
        emit("alert_clear", !g_power.isHardwareFaultLatched());

        // 3. NOR vault: JEDEC probe + last-sector erase/program/read-back.
        const bool nor = g_nor.selfTest();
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

    }

    // 5. Dock bus: bus must ACK bus transactions (adapter presence optional —
    //    absence is not a fault). We probe 0x50..0x57 and count ACKs.
    int acks = 0;
    const uint8_t reg0 = 0;
    uint8_t b = 0;
    {
        const MutexLock dock(g_dock_mutex, pdMS_TO_TICKS(1000));
        for (uint8_t a = 0x50; dock.held() && a <= 0x57; ++a) {
            if (g_dock.writeRead(a, &reg0, 1, &b, 1)) { ++acks; }
        }
        emit("dock_bus", dock.held());  // busy while an adapter is being loaded
        all &= dock.held();
    }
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
    // Upper case only: the display font has no small letters.
    uint8_t mac[6]{};
    esp_efuse_mac_get_default(mac);
    std::snprintf(ssid, s_cap, "CELLBRIDGE-%02X%02X", mac[4], mac[5]);
    std::snprintf(pass, p_cap, "CB-%02X%02X%02X%02X%02X%02X",
                  mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
}

uint32_t csrfToken() {
    static uint32_t tok = 0;
    if (tok == 0) { tok = esp_random() | 1; }
    return tok;
}

constexpr const char* kSettings = "cellbridge";
constexpr const char* kDisplayKey = "display";
constexpr uint8_t kFlippedBit = 1U, kNormalColoursBit = 2U;

void restoreDisplayMode() {
    nvs_handle_t h{};
    if (nvs_open(kSettings, NVS_READONLY, &h) != ESP_OK) { return; }  // nothing stored yet
    uint8_t v = 0;
    if (nvs_get_u8(h, kDisplayKey, &v) == ESP_OK) {
        g_ui.setDisplayMode({(v & kFlippedBit) != 0U, (v & kNormalColoursBit) == 0U});
    }
    nvs_close(h);
}

bool setDisplayMode(bool flipped, bool inverted) {
    g_ui.setDisplayMode({flipped, inverted});
    g_ui.renderLines("CellBridge", "display", "test", "");
    nvs_handle_t h{};
    if (nvs_open(kSettings, NVS_READWRITE, &h) != ESP_OK) { return false; }
    const uint8_t v = static_cast<uint8_t>((flipped ? kFlippedBit : 0U) | (inverted ? 0U : kNormalColoursBit));
    const bool stored = nvs_set_u8(h, kDisplayKey, v) == ESP_OK && nvs_commit(h) == ESP_OK;
    nvs_close(h);
    return stored;
}

// Drawn only when the dock's state changes: the poll must not wipe an armed operation off the screen.
void showDockState(const SyncReport& rep) {
    switch (rep.action) {
        case SyncAction::kKeptCurrent:
        case SyncAction::kFlashed:
        case SyncAction::kBrandProgrammed:
            g_ui.renderLines("CellBridge", "adapter ok", "ready", ""); break;
        case SyncAction::kKeptNewer:
            g_ui.renderLines("CellBridge", "adapter ok", "newer firmware", ""); break;
        case SyncAction::kAwaitingBrand:
            g_ui.renderLines("CellBridge", "new adapter", "console:", "brand <code>"); break;
        case SyncAction::kNoAdapter: {
            char ssid[24] = {}, pass[24] = {};
            wifiCreds(ssid, sizeof(ssid), pass, sizeof(pass));
            g_ui.renderLines("no adapter", "Wi-Fi:", ssid, pass); break;
        }
        case SyncAction::kNoImage:
            g_ui.renderLines("CellBridge", "unknown adapter", "", ""); break;
        case SyncAction::kFailed:
            g_ui.renderLines("CellBridge", "adapter flash FAIL", "take adapter off,", "dock again"); break;
    }
    if (rep.hint[0] != '\0') { ESP_LOGW("dock", "%s", rep.hint); }
}

// ------------------------------------------------------------------ tasks
void dockTask(void*) {
    esp_task_wdt_add(nullptr);
    std::optional<SyncAction> shown;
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
        bool wake_active = false;
        {
            ServiceLock lock;
            wake_active = g_service.wakeActive();
        }
        if (wake_active) {  // wait without the lock, the supervisor needs it
            esp_task_wdt_reset();
            vTaskDelay(pdMS_TO_TICKS(1000));
            continue;
        }
        SyncReport rep{};
        {
            const MutexLock dock(g_dock_mutex, pdMS_TO_TICKS(1000));
            if (!dock.held()) {  // a flash asked for by the user can outlast the watchdog
                esp_task_wdt_reset();
                continue;
            }
            g_dock.setAdapter3v3(true);
            g_dock.delayMs(5);
            SmartAdapterIdentity id{};
            if (g_proxy.discoverAndSync(id, rep)) {
                g_dock.setAdapterVbus(true);
            } else if (rep.action == SyncAction::kAwaitingBrand) {
                // EEPROM answered but was blank — keep 3V3 so the user picks a
                // brand once; VBUS stays OFF until a brand is identified.
                g_dock.setAdapterVbus(false);
            } else {
                // No cartridge (or removal mid-flash): every dock output off.
                g_dock.setAdapterVbus(false);
                g_dock.setAdapter3v3(false);
            }
        }
        g_brand_wanted = rep.action == SyncAction::kAwaitingBrand;
        if (!g_brand_wanted) { g_pending_brand = 0; }  // meant for the adapter that has just been taken off
        if (shown != rep.action) {
            showDockState(rep);
            shown = rep.action;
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
        // Supervises a running wake or balance.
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
            g_ui.renderLines("CellBridge", l, "OK+ARM = run", "BACK = cancel");
        }
        esp_task_wdt_reset();
        vTaskDelay(pdMS_TO_TICKS(50));
    }
}

}  // namespace

extern "C" void app_main(void) {
    constexpr uint32_t kTaskStackBytes = 8192;   // flashing keeps two 256-byte blocks and the display text on the stack
    // 1. ALL power outputs off before anything else (contract requirement).
    hal::forceOutputsOffEarly();

    // Service mutex (created before any task that touches g_service).
    g_service_mutex = xSemaphoreCreateMutex();
    g_dock_mutex = xSemaphoreCreateMutex();
    configASSERT(g_service_mutex != nullptr && g_dock_mutex != nullptr);
    ProtocolRegistry::registerDefaultProtocols(g_registry);

    // 2. SPI bus shared by ST7789 + NOR (separate CS lines).
    spi_bus_config_t sb{};
    sb.mosi_io_num = pins::kSpiMosi.gpio;
    sb.miso_io_num = pins::kSpiMiso.gpio;
    sb.sclk_io_num = pins::kSpiSck.gpio;
    sb.quadwp_io_num = -1; sb.quadhd_io_num = -1;
    sb.max_transfer_sz = St7789::kWidth * 2;   // one display row, the longest transfer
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
    console::status_fn = &statusJson;
    console::flash_adapter_fn = &flashAdapter;
    console::selftest_fn = &selfTest;
    console::arm_fn = &armOp;
    console::confirm_fn = &confirmOp;
    console::set_brand_fn = [](uint8_t b) {
        if (!g_brand_wanted) { return false; }
        g_pending_brand = b;
        return true;
    };
    console::set_display_fn = &setDisplayMode;
    console::arm_flash_fn = []() { g_web_flash_armed = true; return true; };
    console::wifi_creds_fn = &wifiCreds;
    console::csrf_token_fn = &csrfToken;
    webUiInit();              // starts the settings storage
    restoreDisplayMode();
    g_ui.renderLines("CellBridge boot", power_ok ? "INA228 ok" : "INA228 FAIL",
                     st_ok ? "selftest ok" : "SELFTEST FAIL", ssid);
    consoleInit();

    ESP_LOGI("boot", "Wi-Fi AP %s pass %s", ssid, pass);

    xTaskCreate(dockTask, "dock", kTaskStackBytes, nullptr, 5, nullptr);
    xTaskCreate(uiTask, "ui", kTaskStackBytes, nullptr, 4, nullptr);

    for (;;) {
        esp_task_wdt_reset();
        vTaskDelay(pdMS_TO_TICKS(500));
    }
}
