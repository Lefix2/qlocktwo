#include "weather.hpp"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

namespace qlock {
namespace {

const char* const NAMES[SKIES] = {"none", "clear", "scattered", "clouds", "fog", "rain", "snow", "storm"};

struct Code { uint8_t code; Sky sky; float strength; bool ice; };
// Codes de temps present renvoyes par Open-Meteo (table OMM 4677 reduite).
const Code CODES[] = {
    {0, Sky::clear, 1.0f, false}, {1, Sky::clear, 0.7f, false}, {2, Sky::scattered, 0.5f, false}, {3, Sky::clouds, 0.8f, false},
    {45, Sky::fog, 0.7f, false}, {48, Sky::fog, 0.9f, false},
    {51, Sky::rain, 0.1f, false}, {53, Sky::rain, 0.2f, false}, {55, Sky::rain, 0.3f, false}, {56, Sky::rain, 0.2f, true}, {57, Sky::rain, 0.3f, true},
    {61, Sky::rain, 0.4f, false}, {63, Sky::rain, 0.65f, false}, {65, Sky::rain, 1.0f, false}, {66, Sky::rain, 0.45f, true}, {67, Sky::rain, 0.85f, true},
    {71, Sky::snow, 0.35f, false}, {73, Sky::snow, 0.65f, false}, {75, Sky::snow, 1.0f, false}, {77, Sky::snow, 0.2f, false},
    {80, Sky::rain, 0.5f, false}, {81, Sky::rain, 0.75f, false}, {82, Sky::rain, 1.0f, false},
    {85, Sky::snow, 0.5f, false}, {86, Sky::snow, 1.0f, false},
    {95, Sky::storm, 0.6f, false}, {96, Sky::storm, 0.8f, true}, {99, Sky::storm, 1.0f, true},
};

bool number(const char* from, const char* key, double& out) {
    char quoted[32];
    snprintf(quoted, sizeof quoted, "\"%s\":", key);
    const char* at = strstr(from, quoted);
    if (!at) return false;
    at += strlen(quoted);
    char* end;
    out = strtod(at, &end);
    return end != at && out == out && out > -1e6 && out < 1e6;
}

}  // namespace

const char* sky_name(Sky sky) { return NAMES[(int)sky]; }

bool sky_from_name(const char* name, Sky& out) {
    for (int i = 0; i < SKIES; i++)
        if (!strcmp(NAMES[i], name)) { out = (Sky)i; return true; }
    return false;
}

Weather classify(const Report& report) {
    Weather w;
    w.wind = report.wind <= 0 ? 0 : report.wind >= 60 ? 1 : report.wind / 60;
    w.night = !report.day;
    for (const Code& c : CODES)
        if (c.code == report.code) { w.sky = c.sky; w.strength = c.strength; w.ice = c.ice; }
    return w;
}

bool parse_report(const char* json, Report& out) {
    // « current_units » precede « current » et porte les memes cles
    const char* current = strstr(json, "\"current\":{");
    double code, temperature, wind, day;
    if (!current || !strchr(current, '}')) return false;
    if (!number(current, "weather_code", code) || !number(current, "temperature_2m", temperature)) return false;
    if (!number(current, "wind_speed_10m", wind) || !number(current, "is_day", day)) return false;
    if (code < 0 || code > 99) return false;
    out.code = (int)code;
    out.temperature = (float)temperature;
    out.wind = (float)wind;
    out.day = day != 0;
    return true;
}

bool report_url(char* out, size_t size, float latitude, float longitude) {
    const int n = snprintf(out, size,
        "https://api.open-meteo.com/v1/forecast?latitude=%.2f&longitude=%.2f&current=temperature_2m,weather_code,wind_speed_10m,is_day",
        (double)latitude, (double)longitude);
    return n > 0 && (size_t)n < size;
}

}  // namespace qlock
