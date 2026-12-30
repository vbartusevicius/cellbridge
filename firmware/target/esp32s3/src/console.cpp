// USB-CDC console (sdkconfig: CONFIG_ESP_CONSOLE_USB_SERIAL_JTAG=y).
// Commands: status | selftest | flash-adapter | arm <op> | confirm | brand <code> | display <mode> | help
// Every power op is two-step: `arm <reset|balance|pulse|wake>` then `confirm`.
// `confirm` is the only executor and goes through SafetyHealthGate always.
#include "adapter/Brands.hpp"
#include "esp_console.h"
#include "esp_log.h"
#include <stdlib.h>
#include <string.h>

namespace cellbridge::console {
// wired by app_main
extern bool (*flash_adapter_fn)();
extern bool (*selftest_fn)(char* buf, int cap);
extern void (*status_fn)(char* buf, int cap);
extern bool (*arm_fn)(const char* op);
extern bool (*confirm_fn)(char* buf, int cap);
extern bool (*set_brand_fn)(uint8_t brand_code);
extern bool (*set_display_fn)(bool flipped, bool inverted);
}

static int cmd_status(int, char**) {
    char buf[768] = {};
    if (cellbridge::console::status_fn) { cellbridge::console::status_fn(buf, sizeof(buf)); }
    printf("%s\n", buf);
    return 0;
}
static int cmd_flash(int, char**) {
    // explicit typed command = confirmation; auto-flash also runs unattended.
    return (cellbridge::console::flash_adapter_fn &&
            cellbridge::console::flash_adapter_fn()) ? 0 : 1;
}
static int cmd_selftest(int, char**) {
    char buf[512] = {};
    const bool ok = cellbridge::console::selftest_fn &&
                    cellbridge::console::selftest_fn(buf, sizeof(buf));
    printf("%s\n", buf);
    return ok ? 0 : 1;
}
static int cmd_arm(int argc, char** argv) {
    if (argc < 2) {
        printf("usage: arm <reset|balance|pulse|wake>  then: confirm\n");
        return 1;
    }
    if (cellbridge::console::arm_fn && cellbridge::console::arm_fn(argv[1])) {
        printf("armed %s — type 'confirm' within 30 s to execute\n", argv[1]);
        return 0;
    }
    printf("unknown op '%s'\n", argv[1]);
    return 1;
}
static int cmd_confirm(int, char**) {
    char buf[256] = {};
    const bool ok = cellbridge::console::confirm_fn &&
                    cellbridge::console::confirm_fn(buf, sizeof(buf));
    printf("%s\n", buf[0] ? buf : "nothing armed");
    return ok ? 0 : 1;
}
static int cmd_brand(int argc, char** argv) {
    // One-time answer for a blank adapter EEPROM (asked, never guessed).
    if (argc < 2) { printf("usage: brand <1 Makita LXT|2 Milwaukee|3 HiKOKI|4 DeWalt|6 Makita XGT>\n"); return 1; }
    const long b = strtol(argv[1], nullptr, 0);
    if (b < 1 || b > 6 || cellbridge::adapter::findBrand(static_cast<uint8_t>(b)) == nullptr) { printf("invalid brand\n"); return 1; }
    const bool ok = cellbridge::console::set_brand_fn &&
                    cellbridge::console::set_brand_fn(static_cast<uint8_t>(b));
    printf("%s\n", ok ? "accepted, the adapter is written within a second" : "refused: no new adapter is docked");
    return ok ? 0 : 1;
}
static int cmd_display(int argc, char** argv) {
    const long m = argc < 2 ? -1 : strtol(argv[1], nullptr, 10);
    if (m < 0 || m > 3) {
        printf("usage: display <0..3>  try each until the text is upright and white on black; it is stored\n");
        return 1;
    }
    const bool ok = cellbridge::console::set_display_fn &&
                    cellbridge::console::set_display_fn((m & 1) != 0, (m & 2) == 0);
    printf("%s\n", ok ? "stored" : "shown, but could not be stored");
    return ok ? 0 : 1;
}
static int cmd_coredump(int, char**) {
    // NOT implemented until CONFIG_ESP_COREDUMP_TO_FLASH is validated at EVT —
    // kept out of `help` so nobody thinks it exists.
    printf("coredump: not implemented (needs CONFIG_ESP_COREDUMP_TO_FLASH)\n");
    return 1;
}

extern "C" void consoleInit() {
    esp_console_repl_config_t rc = ESP_CONSOLE_REPL_CONFIG_DEFAULT();
    rc.prompt = "cellbridge> ";
    rc.task_stack_size = 8192;  // flash-adapter and selftest run on this stack
    esp_console_repl_t* repl = nullptr;
#if CONFIG_ESP_CONSOLE_USB_SERIAL_JTAG
    esp_console_dev_usb_serial_jtag_config_t hw = ESP_CONSOLE_DEV_USB_SERIAL_JTAG_CONFIG_DEFAULT();
    esp_console_new_repl_usb_serial_jtag(&hw, &rc, &repl);
#endif
    esp_console_cmd_t s{"status",   "system status",              nullptr, &cmd_status,   nullptr, nullptr, nullptr};
    esp_console_cmd_t f{"flash-adapter", "re-flash docked adapter", nullptr, &cmd_flash,   nullptr, nullptr, nullptr};
    esp_console_cmd_t t{"selftest", "INA228/NOR/rails/dock self-test", nullptr, &cmd_selftest, nullptr, nullptr, nullptr};
    esp_console_cmd_t a{"arm",      "arm power op (reset|balance|pulse|wake)", nullptr, &cmd_arm, nullptr, nullptr, nullptr};
    esp_console_cmd_t k{"confirm",  "execute the armed op (gated)", nullptr, &cmd_confirm, nullptr, nullptr, nullptr};
    esp_console_cmd_t b{"brand",    "answer blank-EEPROM brand prompt once", nullptr, &cmd_brand, nullptr, nullptr, nullptr};
    esp_console_cmd_t d{"display",  "turn the picture or swap its colours (0..3)", nullptr, &cmd_display, nullptr, nullptr, nullptr};
    esp_console_register_help_command();
    esp_console_cmd_register(&s); esp_console_cmd_register(&f);
    esp_console_cmd_register(&t); esp_console_cmd_register(&a);
    esp_console_cmd_register(&k); esp_console_cmd_register(&b);
    esp_console_cmd_register(&d);
    (void)cmd_coredump;  // registered only after EVT flash-coredump bring-up
    if (repl) { esp_console_start_repl(repl); }
}
