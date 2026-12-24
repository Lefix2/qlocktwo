#include "store.hpp"

#include <esp_log.h>
#include <nvs_flash.h>
#include <string.h>

namespace store {
namespace {
const char* const TAG = "memoire";
}

void begin() {
    const esp_err_t e = nvs_flash_init();
    if (e == ESP_OK) return;
    ESP_LOGW(TAG, "%s : effacee", esp_err_to_name(e));
    ESP_ERROR_CHECK(nvs_flash_erase());
    ESP_ERROR_CHECK(nvs_flash_init());
}

void load(qlock::Settings& s) {
    char text[qlock::SETTINGS_TEXT];
    size_t size = sizeof text;
    nvs_handle_t h;
    if (nvs_open("horloge", NVS_READONLY, &h) != ESP_OK) return;
    if (nvs_get_blob(h, "reglages", text, &size) != ESP_OK) size = 0;
    nvs_close(h);
    for (const char *line = text, *end = text + size; line < end;) {          // une ligne devenue invalide ne perd pas les autres
        const char* stop = (const char*)memchr(line, '\n', (size_t)(end - line));
        if (!stop) stop = end;
        if (!qlock::apply_settings(s, line, (size_t)(stop - line))) ESP_LOGW(TAG, "ligne ignoree : %.*s", (int)(stop - line), line);
        line = stop + 1;
    }
}

void save(const qlock::Settings& s) {
    char text[qlock::SETTINGS_TEXT];
    const size_t size = qlock::write_settings(s, text);
    nvs_handle_t h;
    if (nvs_open("horloge", NVS_READWRITE, &h) != ESP_OK) return;
    if (nvs_set_blob(h, "reglages", text, size) != ESP_OK || nvs_commit(h) != ESP_OK) ESP_LOGE(TAG, "reglages non enregistres");
    nvs_close(h);
}

}  // namespace store
