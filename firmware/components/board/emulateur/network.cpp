// Le reseau de QEMU a la place du Wi-Fi. Deux noms servent aux essais : « absent » est introuvable, et le mot de passe
// « mauvais mot de passe » est refuse ; tout autre reseau donne acces a Internet.
#include "network.hpp"

#include <esp_eth.h>
#include <esp_event.h>
#include <esp_log.h>
#include <esp_netif.h>
#include <esp_timer.h>
#include <nvs.h>
#include <string.h>

using qlock::Link;

namespace network {
namespace {

Link link_ = Link::none;
char ssid_[33] = "";
esp_eth_handle_t eth_;
esp_timer_handle_t found_;
bool scanned_ = false;
void (*changed_)();
constexpr char NEARBY[] = "-48,1,Maison\n-61,1,Voisin = 2\n-79,0,Caf\xC3\xA9 libre\n";

void remember() {
    nvs_handle_t h;
    if (nvs_open("reseau", NVS_READWRITE, &h) != ESP_OK) return;
    nvs_set_str(h, "nom", ssid_);
    nvs_commit(h);
    nvs_close(h);
}

void connect() { link_ = Link::joining; if (esp_eth_start(eth_) != ESP_OK) link_ = Link::on; }

}  // namespace

void begin(bool, void (*on_change)()) {
    changed_ = on_change;
    const esp_timer_create_args_t timer = {.callback = [](void*) { scanned_ = true; changed_(); }, .arg = nullptr, .dispatch_method = ESP_TIMER_TASK, .name = "scan", .skip_unhandled_events = true};
    ESP_ERROR_CHECK(esp_timer_create(&timer, &found_));
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    const esp_netif_config_t netif = ESP_NETIF_DEFAULT_ETH();
    esp_netif_t* interface = esp_netif_new(&netif);
    const eth_mac_config_t mac = ETH_MAC_DEFAULT_CONFIG();
    eth_phy_config_t phy = ETH_PHY_DEFAULT_CONFIG();
    phy.autonego_timeout_ms = 100;
    const esp_eth_config_t config = ETH_DEFAULT_CONFIG(esp_eth_mac_new_openeth(&mac), esp_eth_phy_new_dp83848(&phy));
    ESP_ERROR_CHECK(esp_eth_driver_install(&config, &eth_));
    ESP_ERROR_CHECK(esp_netif_attach(interface, esp_eth_new_netif_glue(eth_)));
    esp_event_handler_register(IP_EVENT, IP_EVENT_ETH_GOT_IP, [](void*, esp_event_base_t, int32_t, void*) { link_ = Link::on; changed_(); }, nullptr);
    nvs_handle_t h;
    size_t size = sizeof ssid_;
    if (nvs_open("reseau", NVS_READONLY, &h) == ESP_OK) { if (nvs_get_str(h, "nom", ssid_, &size) != ESP_OK) ssid_[0] = 0; nvs_close(h); }
    if (ssid_[0]) connect();
}

void join(const char* ssid, const char* password) {
    esp_eth_stop(eth_);
    strlcpy(ssid_, ssid, sizeof ssid_);
    remember();
    if (!strcmp(ssid, "absent")) link_ = Link::absent;
    else if (!strcmp(password, "mauvais mot de passe")) link_ = Link::refused;
    else connect();
    changed_();
}

void forget() { esp_eth_stop(eth_); ssid_[0] = 0; remember(); link_ = Link::none; changed_(); }
void scan() { scanned_ = false; esp_timer_start_once(found_, 300000); }

size_t networks(char (&out)[qlock::SETTINGS_TEXT]) {
    const size_t size = scanned_ ? sizeof NEARBY - 1 : 0;
    memcpy(out, NEARBY, size);
    return size;
}

bool connected() { return link_ == Link::on; }
void status(qlock::State& out) { out.link = link_; strlcpy(out.ssid, ssid_, sizeof out.ssid); out.rssi = link_ == Link::on ? -48 : 0; }

}  // namespace network
