// Ce que l'application lit et demande, en dehors des reglages. Meme forme : une ligne « cle=valeur » par information.
#pragma once
#include "output.hpp"
#include "settings.hpp"
#include "weather.hpp"

namespace qlock {

enum class Source : uint8_t { none, buttons, phone, chip, internet };      // qui a donne l'heure
enum class Link : uint8_t { none, joining, on, refused, absent };          // Wi-Fi : pas de reseau choisi, en cours, relie, mot de passe refuse, introuvable

struct State {
    int64_t time = 0;                      // secondes depuis 1970, temps universel ; 0 = inconnue
    Source source = Source::none;
    Link link = Link::none;
    char ssid[33] = "";
    int rssi = 0;                          // dBm
    bool reported = false;                 // `report` a moins de trois heures
    Report report;
    float lux = -1;                        // lumiere au dos de l'horloge ; -1 = capteur muet
    float level = 0;                       // luminosite appliquee, 0 a 1
    float milliamps = 0, volts = 0;
    Supply supply = Supply::none;
    bool chip = false, chain = false;      // horloge temps reel et chaine de LED en etat
    int phones = 0;                        // telephones appaires
};

size_t write_state(const State& state, char (&out)[SETTINGS_TEXT]);

struct Command {
    int64_t time_ms = 0;                   // mise a l'heure ; 0 = non
    bool trial = false;                    // jouer une animation pendant `seconds`
    Weather weather;
    float seconds = 0;
    bool scan = false, join = false, test = false;
    char ssid[33] = "", password[65] = "";
    bool forget_wifi = false, forget_phones = false, forget_all = false;
};

// « time=1798108205000 », « try=storm,80,30,0,0,20 », « scan=1 », « wifi=nom » et « pass=secret », « test=leds »,
// « forget=wifi », « forget=phones », « forget=all ». Faux si une ligne n'a pas de sens.
bool parse_command(const char* text, size_t size, Command& out);

}  // namespace qlock
