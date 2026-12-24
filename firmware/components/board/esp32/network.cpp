#include "network.hpp"

#include <esp_event.h>
#include <esp_log.h>
#include <esp_netif.h>
#include <esp_timer.h>
#include <esp_wifi.h>
#include <freertos/FreeRTOS.h>
#include <freertos/semphr.h>
#include <stdio.h>
#include <string.h>

using qlock::Link;

namespace network {
namespace {

const char* const TAG = "wifi";
const SemaphoreHandle_t lock = xSemaphoreCreateRecursiveMutex();               // protege tout ce qui suit
Link link_ = Link::none;
char ssid_[33] = "", list_[qlock::SETTINGS_TEXT] = "";
size_t list_size_ = 0;
bool scanning_ = false;
int wait_s_ = 1;                                           // avant le prochain essai : 1, 2, 4... 60 s
esp_timer_handle_t retry_ = nullptr;
void (*changed_)();

struct Guard {
    Guard() { xSemaphoreTakeRecursive(lock, portMAX_DELAY); }
    ~Guard() { xSemaphoreGiveRecursive(lock); }
};

void later() {
    esp_timer_stop(retry_);
    esp_timer_start_once(retry_, (uint64_t)wait_s_ * 1000000);
    wait_s_ = wait_s_ < 32 ? wait_s_ * 2 : 60;
}

void connect() {
    if (!ssid_[0] || scanning_ || link_ == Link::on) return;       // une recherche en cours serait abandonnee
    if (link_ == Link::none) link_ = Link::joining;
    if (esp_wifi_connect() != ESP_OK) later();
}

void collect() {
    static wifi_ap_record_t found[24];
    uint16_t count = 24;
    if (esp_wifi_scan_get_ap_records(&count, found) != ESP_OK) return;
    list_size_ = 0;
    for (int i = 0; i < count; i++) {
        const char* name = (const char*)found[i].ssid;
        bool keep = name[0] != 0;
        for (const char* c = name; *c; c++) keep = keep && (uint8_t)*c >= 0x20 && *c != 0x7F;
        for (int k = 0; k < i && keep; k++) keep = strcmp(name, (const char*)found[k].ssid) != 0;      // une borne par reseau
        char line[48];
        const int n = snprintf(line, sizeof line, "%d,%d,%s\n", found[i].rssi, found[i].authmode != WIFI_AUTH_OPEN, name);
        if (!keep || list_size_ + (size_t)n > sizeof list_) continue;
        memcpy(list_ + list_size_, line, (size_t)n);
        list_size_ += (size_t)n;
    }
}

void on_event(void*, esp_event_base_t base, int32_t id, void* data) {
    {
        Guard g;
        if (base == IP_EVENT) {
            esp_timer_stop(retry_);
            link_ = Link::on;
            wait_s_ = 1;
            ESP_LOGI(TAG, "relie");
        } else if (id == WIFI_EVENT_STA_START) {
            connect();
        } else if (id == WIFI_EVENT_SCAN_DONE) {
            scanning_ = false;
            collect();
            connect();
        } else if (id == WIFI_EVENT_STA_DISCONNECTED) {
            const uint8_t reason = ((const wifi_event_sta_disconnected_t*)data)->reason;
            if (ssid_[0]) switch (reason) {
                case WIFI_REASON_NO_AP_FOUND:
                case WIFI_REASON_NO_AP_FOUND_IN_RSSI_THRESHOLD: link_ = Link::absent; break;
                case WIFI_REASON_4WAY_HANDSHAKE_TIMEOUT:
                case WIFI_REASON_HANDSHAKE_TIMEOUT:
                case WIFI_REASON_AUTH_FAIL:
                case WIFI_REASON_NO_AP_FOUND_W_COMPATIBLE_SECURITY:
                case WIFI_REASON_NO_AP_FOUND_IN_AUTHMODE_THRESHOLD: link_ = Link::refused; break;
                default: link_ = Link::joining;                // coupure, ou depart demande par join() et scan()
            }
            ESP_LOGW(TAG, "coupe (raison %d)", reason);
            if (ssid_[0]) later();
        } else return;
    }
    changed_();
}

}  // namespace

void begin(bool europe, void (*on_change)()) {
    changed_ = on_change;
    const esp_timer_create_args_t timer = {.callback = [](void*) { Guard g; connect(); }, .arg = nullptr, .dispatch_method = ESP_TIMER_TASK, .name = "wifi", .skip_unhandled_events = true};
    ESP_ERROR_CHECK(esp_timer_create(&timer, &retry_));
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    esp_netif_set_hostname(esp_netif_create_default_wifi_sta(), "horloge");
    const wifi_init_config_t init = WIFI_INIT_CONFIG_DEFAULT();
    wifi_config_t c;
    const bool ok = esp_wifi_init(&init) == ESP_OK && esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, on_event, nullptr) == ESP_OK
        && esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, on_event, nullptr) == ESP_OK && esp_wifi_set_mode(WIFI_MODE_STA) == ESP_OK
        && esp_wifi_get_config(WIFI_IF_STA, &c) == ESP_OK;
    if (!ok) { ESP_LOGE(TAG, "indisponible"); return; }    // l'horloge marche sans
    memcpy(ssid_, c.sta.ssid, sizeof c.sta.ssid);          // reseau garde en memoire par le pilote
    if (europe) esp_wifi_set_country_code("FR", true);     // canaux 12 et 13 ; ailleurs, seulement ceux permis partout
    esp_wifi_start();
}

void join(const char* ssid, const char* password) {
    Guard g;
    wifi_config_t c = {};
    memcpy(c.sta.ssid, ssid, strnlen(ssid, sizeof c.sta.ssid));                // pleins, ces champs n'ont pas de zero final
    memcpy(c.sta.password, password, strnlen(password, sizeof c.sta.password));
    c.sta.scan_method = WIFI_ALL_CHANNEL_SCAN;             // la borne la plus forte, s'il y en a plusieurs
    c.sta.sort_method = WIFI_CONNECT_AP_BY_SIGNAL;
    c.sta.threshold.authmode = password[0] ? WIFI_AUTH_WPA2_PSK : WIFI_AUTH_OPEN;
    c.sta.pmf_cfg.capable = true;
    c.sta.sae_pwe_h2e = WPA3_SAE_PWE_BOTH;
    esp_timer_stop(retry_);
    esp_wifi_scan_stop();
    scanning_ = false;
    esp_wifi_disconnect();
    if (esp_wifi_set_config(WIFI_IF_STA, &c) != ESP_OK) ESP_LOGE(TAG, "identifiants refuses par le pilote");
    strlcpy(ssid_, ssid, sizeof ssid_);
    link_ = Link::joining;
    wait_s_ = 1;
    connect();
}

void forget() {
    Guard g;
    wifi_config_t c = {};
    esp_timer_stop(retry_);
    esp_wifi_disconnect();
    esp_wifi_set_config(WIFI_IF_STA, &c);
    ssid_[0] = 0;
    link_ = Link::none;
}

void scan() {
    Guard g;
    list_size_ = 0;
    if (link_ != Link::on) { esp_timer_stop(retry_); esp_wifi_disconnect(); }      // pas de recherche pendant une connexion
    scanning_ = esp_wifi_scan_start(nullptr, false) == ESP_OK;
    if (!scanning_) connect();
}

size_t networks(char (&out)[qlock::SETTINGS_TEXT]) {
    Guard g;
    memcpy(out, list_, list_size_);
    return list_size_;
}

bool connected() { Guard g; return link_ == Link::on; }

void status(qlock::State& out) {
    Guard g;
    out.link = link_;
    strlcpy(out.ssid, ssid_, sizeof out.ssid);
    out.rssi = 0;
    if (link_ == Link::on) esp_wifi_sta_get_rssi(&out.rssi);
}

}  // namespace network
