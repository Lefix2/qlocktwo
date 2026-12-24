#include "internet.hpp"

#include <esp_crt_bundle.h>
#include <esp_http_client.h>
#include <esp_log.h>
#include <esp_netif_sntp.h>
#include <esp_timer.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>

#include "app.hpp"
#include "network.hpp"

namespace internet {
namespace {

const char* const TAG = "internet";
constexpr int EVERY = 15 * 60, STALE = 3 * 3600;           // le service se met a jour tous les quarts d'heure
TaskHandle_t task_ = nullptr;

bool fetch(const qlock::Settings& s, qlock::Report& out) {
    static char url[256], body[1024];
    if (!qlock::report_url(url, sizeof url, s.latitude, s.longitude)) return false;
    esp_http_client_config_t c = {};
    c.url = url;
    c.crt_bundle_attach = esp_crt_bundle_attach;
    c.timeout_ms = 15000;
    const esp_http_client_handle_t h = esp_http_client_init(&c);
    bool ok = false;
    if (h && esp_http_client_open(h, 0) == ESP_OK && esp_http_client_fetch_headers(h) >= 0) {
        const int size = esp_http_client_read_response(h, body, sizeof body - 1);
        body[size > 0 ? size : 0] = 0;
        ok = esp_http_client_get_status_code(h) == 200 && qlock::parse_report(body, out);
        if (!ok) ESP_LOGW(TAG, "meteo : reponse %d refusee", esp_http_client_get_status_code(h));
    }
    esp_http_client_cleanup(h);
    return ok;
}

void run(void*) {
    bool clock = false;
    int64_t next = 0, last = -1;                           // secondes depuis la mise sous tension
    int pause = 60;                                        // apres un echec : 1, 2, 4, 8 puis 15 min
    float latitude = 0, longitude = 0;
    for (;;) {
        ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(10000));
        const int64_t now = esp_timer_get_time() / 1000000;
        const qlock::Settings s = app::settings();
        const bool wanted = s.show != qlock::Show::off && s.located();         // animations coupees : rien n'est demande
        if (!wanted || s.latitude != latitude || s.longitude != longitude || (last >= 0 && now - last > STALE)) {
            if (last >= 0) app::report(nullptr);
            if (s.latitude != latitude || s.longitude != longitude) next = 0;
            latitude = s.latitude;
            longitude = s.longitude;
            last = -1;
        }
        if (!network::connected()) continue;
        if (!clock) {
            esp_sntp_config_t c = ESP_NETIF_SNTP_DEFAULT_CONFIG("pool.ntp.org");
            c.sync_cb = [](struct timeval*) { app::time_synced(); };
            clock = esp_netif_sntp_init(&c) == ESP_OK;
        }
        if (!wanted || now < next) continue;
        qlock::Report r;
        if (fetch(s, r)) {
            ESP_LOGI(TAG, "meteo : code %d, %.1f degres, vent %.0f km/h", r.code, (double)r.temperature, (double)r.wind);
            app::report(&r);
            last = now;
            next = now + EVERY;
            pause = 60;
        } else {
            next = now + pause;
            pause = pause < EVERY / 2 ? pause * 2 : EVERY;
        }
    }
}

}  // namespace

void begin() { xTaskCreatePinnedToCore(run, "internet", 8192, nullptr, 2, &task_, 0); }
void wake() { if (task_) xTaskNotifyGive(task_); }

}  // namespace internet
