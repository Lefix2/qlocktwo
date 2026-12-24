// Le temps qu'il fait, tel que les animations le montrent, et la lecture du service meteo.
#pragma once
#include <stddef.h>
#include <stdint.h>

namespace qlock {

enum class Sky : uint8_t { none, clear, scattered, clouds, fog, rain, snow, storm };
constexpr int SKIES = 8;

struct Weather {
    Sky sky = Sky::none;
    float strength = 0.6f;                 // bruine 0.15, averse violente 1
    float wind = 0;                        // 0 calme, 1 a partir de 60 km/h
    bool night = false;
    bool ice = false;                      // pluie verglacante, grele
};

const char* sky_name(Sky sky);             // « clear », « rain »... : noms du protocole Bluetooth
bool sky_from_name(const char* name, Sky& out);

struct Report {                            // ce qu'on garde d'une reponse d'Open-Meteo
    int code = -1;                         // code de temps de l'OMM
    float temperature = 0;                 // degres Celsius
    float wind = 0;                        // km/h
    bool day = true;
};

Weather classify(const Report& report);
bool parse_report(const char* json, Report& out);                       // faux si la reponse est incomplete
bool report_url(char* out, size_t size, float latitude, float longitude);

}  // namespace qlock
