// Acces a Internet : le Wi-Fi, ou le reseau de l'emulateur.
#pragma once
#include "protocol.hpp"

namespace network {

void begin(bool europe, void (*on_change)());              // `on_change` : l'etat ou la liste des reseaux a change
void join(const char* ssid, const char* password);         // garde les identifiants et se connecte
void forget();
void scan();
size_t networks(char (&out)[qlock::SETTINGS_TEXT]);        // une ligne « dBm,protege,nom » par reseau, le plus fort d'abord
bool connected();
void status(qlock::State& out);                            // remplit link, ssid et rssi

}  // namespace network
