// Ce que les taches s'echangent. La boucle de main.cpp tient l'affichage, l'heure et les composants ;
// les taches Bluetooth et Internet lisent et deposent ici.
#pragma once
#include "protocol.hpp"

namespace app {

qlock::Settings settings();                                // copie
size_t settings_text(char (&out)[qlock::SETTINGS_TEXT]);
bool change_settings(const char* text, size_t size);       // faux si une ligne est refusee
size_t state_text(char (&out)[qlock::SETTINGS_TEXT]);
bool command(const char* text, size_t size);               // faux si elle n'a pas de sens

void pairing_code(uint32_t code);                          // a afficher sur les lettres
void pairing_over(bool done);

void report(const qlock::Report* report);                  // nouvelle meteo ; nullptr : plus de meteo recente
void time_synced();                                        // Internet vient de regler l'heure

}  // namespace app
