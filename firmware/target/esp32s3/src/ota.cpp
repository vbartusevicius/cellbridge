// OTA with rollback: next-OTA-partition write via esp_https_ota is the
// operator path; rollback safety = new image stays ESP_OTA_IMG_NEW until a
// full self-test (SPI NOR ID + INA228 read-back + I2C dock scan) marks it
// valid. A failed first boot falls back automatically (RTC fast boot count).
#include "esp_ota_ops.h"
#include "esp_https_ota.h"
#include "esp_log.h"
#include "esp_http_client.h"

static const char* TAG = "ota";

bool otaSelfTestPassedMarkValid(bool self_test_ok) {
    const esp_partition_t* p = esp_ota_get_running_partition();
    esp_ota_img_states_t st;
    if (esp_ota_get_state_partition(p, &st) != ESP_OK) { return false; }
    if (st == ESP_OTA_IMG_NEW || st == ESP_OTA_IMG_PENDING_VERIFY) {
        if (self_test_ok) {
            return esp_ota_mark_app_valid_cancel_rollback() == ESP_OK;
        }
        ESP_LOGE(TAG, "self-test failed -> mark invalid & rollback");
        esp_ota_mark_app_invalid_rollback_and_reboot();
        return false;
    }
    return true;
}

esp_err_t otaApplyFromUrl(const char* https_url_pem_bundle) {
    esp_http_client_config_t hc{};
    hc.url = https_url_pem_bundle;
    esp_https_ota_config_t oc{};
    oc.http_config = &hc;
    esp_https_ota_handle_t h = nullptr;
    if (esp_https_ota_begin(&oc, &h) != ESP_OK) { return ESP_FAIL; }
    while (esp_https_ota_perform(h) == ESP_ERR_HTTPS_OTA_IN_PROGRESS) { }
    if (!esp_https_ota_is_complete_data_received(h)) {
        esp_https_ota_abort(h);
        return ESP_FAIL;
    }
    return esp_https_ota_finish(h);   // caller reboots; validity via self-test
}
