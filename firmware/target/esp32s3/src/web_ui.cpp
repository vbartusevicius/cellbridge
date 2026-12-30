// Wi-Fi AP (WPA2, per-device password from eFuse MAC shown on LCD) + JSON API.
// State-changing POSTs require the per-boot CSRF token (X-CB-Token header —
// a cross-origin page cannot read it, and the AP itself is WPA2-protected).
// Power/write ops only ARM here: execution requires physical OK+ARM on the
// device (or the USB console) — a remote request alone never fires power.
#include "cellbridge/WebAssets.hpp"
#include "esp_wifi.h"
#include "esp_http_server.h"
#include "esp_event.h"
#include "nvs_flash.h"
#include "esp_log.h"
#include <cstdio>
#include <cstring>

namespace cellbridge::console {  // hooks wired by app_main
extern bool (*flash_adapter_fn)();
extern bool (*arm_flash_fn)();
extern void (*status_fn)(char* buf, int cap);
extern bool (*arm_fn)(const char* op);
extern bool (*confirm_fn)(char* buf, int cap);
extern void (*wifi_creds_fn)(char* ssid, int s_cap, char* pass, int p_cap);
extern uint32_t (*csrf_token_fn)();
}

static httpd_handle_t s_srv;

static bool csrfOk(httpd_req_t* r) {
    if (!cellbridge::console::csrf_token_fn) { return false; }
    char want[12];
    std::snprintf(want, sizeof(want), "%08lx",
                  static_cast<unsigned long>(cellbridge::console::csrf_token_fn()));
    char got[12] = {};
    if (httpd_req_get_hdr_value_str(r, "X-CB-Token", got, sizeof(got)) != ESP_OK) { return false; }
    return std::strcmp(want, got) == 0;
}

static esp_err_t refuse(httpd_req_t* r, const char* why) {
    httpd_resp_set_status(r, "403 Forbidden");
    httpd_resp_set_type(r, "application/json");
    httpd_resp_sendstr(r, why);
    return ESP_FAIL;
}

static esp_err_t get_status(httpd_req_t* r) {
    char buf[768] = {};
    if (cellbridge::console::status_fn) { cellbridge::console::status_fn(buf, sizeof(buf)); }
    httpd_resp_set_type(r, "application/json");
    httpd_resp_send(r, buf, HTTPD_RESP_USE_STRLEN);
    return ESP_OK;
}
static esp_err_t get_token(httpd_req_t* r) {
    // Same-origin JS reads this; browsers block cross-origin reads (no CORS),
    // which is what makes it a CSRF token and not just a password.
    char buf[48];
    std::snprintf(buf, sizeof(buf), "{\"token\":\"%08lx\"}",
                  static_cast<unsigned long>(cellbridge::console::csrf_token_fn()));
    httpd_resp_set_type(r, "application/json");
    httpd_resp_sendstr(r, buf);
    return ESP_OK;
}
static esp_err_t post_arm(httpd_req_t* r) {
    if (!csrfOk(r)) { return refuse(r, "{\"err\":\"bad token\"}"); }
    char body[64] = {};
    const int n = httpd_req_recv(r, body, sizeof(body) - 1);
    if (n <= 0) { return refuse(r, "{\"err\":\"empty body\"}"); }
    // op name = whole JSON-lite body: {"op":"pulse"} — extract between quotes
    char op[16] = {};
    const char* k = std::strstr(body, "\"op\"");
    if (k) {
        const char* q1 = std::strchr(k + 4, '"');
        if (q1) {
            const char* q2 = std::strchr(q1 + 1, '"');
            if (q2 && q2 - q1 - 1 < static_cast<long>(sizeof(op))) {
                std::memcpy(op, q1 + 1, static_cast<std::size_t>(q2 - q1 - 1));
            }
        }
    }
    const bool ok = cellbridge::console::arm_fn && op[0] && cellbridge::console::arm_fn(op);
    httpd_resp_set_type(r, "application/json");
    httpd_resp_sendstr(r, ok ? "{\"armed\":true,\"confirm\":\"OK+ARM on device\"}"
                             : "{\"armed\":false}");
    return ESP_OK;
}
static esp_err_t post_flash(httpd_req_t* r) {
    if (!csrfOk(r)) { return refuse(r, "{\"err\":\"bad token\"}"); }
    // Arms the reflash; the device requires physical OK+ARM (or the USB
    // console) to actually run erase/write — never remote-only.
    const bool ok = cellbridge::console::arm_flash_fn && cellbridge::console::arm_flash_fn();
    httpd_resp_set_type(r, "application/json");
    httpd_resp_sendstr(r, ok ? "{\"flash\":\"armed\",\"confirm\":\"OK+ARM on device\"}"
                             : "{\"flash\":\"error\"}");
    return ESP_OK;
}
static esp_err_t get_index(httpd_req_t* r) {
    httpd_resp_set_type(r, "text/html");
    httpd_resp_set_hdr(r, "Content-Encoding", "gzip");
    httpd_resp_send(r, reinterpret_cast<const char*>(cellbridge::web::kIndexHtmlGz),
                    sizeof(cellbridge::web::kIndexHtmlGz));
    return ESP_OK;
}

extern "C" void webUiInit() {
    nvs_flash_init();
    esp_netif_init();
    esp_event_loop_create_default();
    esp_netif_create_default_wifi_ap();
    wifi_init_config_t wi = WIFI_INIT_CONFIG_DEFAULT();
    esp_wifi_init(&wi);
    wifi_config_t ap{};
    char ssid[24] = "cellbridge", pass[24] = {};
    if (cellbridge::console::wifi_creds_fn) {
        cellbridge::console::wifi_creds_fn(ssid, sizeof(ssid), pass, sizeof(pass));
    }
    std::strcpy(reinterpret_cast<char*>(ap.ap.ssid), ssid);
    ap.ap.ssid_len = static_cast<uint8_t>(std::strlen(ssid));
    std::strcpy(reinterpret_cast<char*>(ap.ap.password), pass);
    ap.ap.channel = 6;
    ap.ap.max_connection = 2;
    ap.ap.authmode = WIFI_AUTH_WPA2_PSK;          // never open
    ap.ap.pmf_cfg = {.capable = true, .required = false};
    esp_wifi_set_mode(WIFI_MODE_AP);
    esp_wifi_set_config(WIFI_IF_AP, &ap);
    esp_wifi_start();

    httpd_config_t hc = HTTPD_DEFAULT_CONFIG();
    hc.stack_size = 8192;     // status and selftest run on this stack
    httpd_start(&s_srv, &hc);
    const httpd_uri_t u1{"/status",        HTTP_GET,  get_status, nullptr};
    const httpd_uri_t u2{"/flash-adapter", HTTP_POST, post_flash, nullptr};
    const httpd_uri_t u3{"/",              HTTP_GET,  get_index,  nullptr};
    const httpd_uri_t u4{"/token",         HTTP_GET,  get_token,  nullptr};
    const httpd_uri_t u5{"/power-op",      HTTP_POST, post_arm,   nullptr};
    httpd_register_uri_handler(s_srv, &u1);
    httpd_register_uri_handler(s_srv, &u2);
    httpd_register_uri_handler(s_srv, &u3);
    httpd_register_uri_handler(s_srv, &u4);
    httpd_register_uri_handler(s_srv, &u5);
}
