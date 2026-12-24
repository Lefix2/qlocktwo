#include "protocol.hpp"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

namespace qlock {

size_t write_state(const State& s, char (&out)[SETTINGS_TEXT]) {
    static const char* const SOURCES[] = {"none", "buttons", "phone", "chip", "internet"};
    static const char* const LINKS[] = {"none", "joining", "on", "refused", "absent"};
    static const char* const SUPPLIES[] = {"none", "usb", "medium", "high"};
    int n = snprintf(out, sizeof out, "version=%s\ntime=%lld\nsource=%s\nwifi=%s\nssid=%s\nrssi=%d\n", REVISION, (long long)s.time, SOURCES[(int)s.source],
                     LINKS[(int)s.link], s.ssid, s.rssi);
    if (s.reported)
        n += snprintf(out + n, sizeof out - (size_t)n, "code=%d\ntemp=%.1f\nwind=%.0f\nday=%d\n", s.report.code, (double)s.report.temperature,
                      (double)s.report.wind, s.report.day);
    n += snprintf(out + n, sizeof out - (size_t)n, "lux=%.2f\nlevel=%.0f\nma=%.0f\nvolts=%.2f\nsupply=%s\nchip=%d\nleds=%d\nphones=%d\n", (double)s.lux,
                  (double)(s.level * 100), (double)s.milliamps, (double)s.volts, SUPPLIES[(int)s.supply], s.chip, s.chain, s.phones);
    return (size_t)n < sizeof out ? (size_t)n : 0;         // au plus long, 300 octets environ
}

bool parse_command(const char* text, size_t size, Command& out) {
    Command c;
    const char* const end = text + size;
    Line l;
    bool password = false;
    while (text < end) {
        if (!next_line(text, end, l)) return false;
        const auto is = [&](const char* key) { return !strcmp(l.key, key); };
        const auto says = [&](const char* value) { return !strcmp(l.value, value); };
        if (is("time")) {
            char* stop;
            c.time_ms = strtoll(l.value, &stop, 10);
            if (*stop || c.time_ms < 1735689600000 || c.time_ms >= 4102444800000) return false;    // de 2025 a 2099
        } else if (is("try")) {
            char name[12];
            int strength, wind, night, ice, seconds, read = 0;
            if (sscanf(l.value, "%11[a-z],%d,%d,%d,%d,%d%n", name, &strength, &wind, &night, &ice, &seconds, &read) != 6 || l.value[read]) return false;
            if (!sky_from_name(name, c.weather.sky) || strength < 0 || strength > 100 || wind < 0 || wind > 100 || seconds < 0 || seconds > 120) return false;
            c.weather.strength = (float)strength / 100;
            c.weather.wind = (float)wind / 100;
            c.weather.night = night != 0;
            c.weather.ice = ice != 0;
            c.seconds = (float)seconds;
            c.trial = true;
        } else if (is("scan")) c.scan = true;
        else if (is("test")) { if (!says("leds")) return false; c.test = true; }
        else if (is("wifi")) {
            if (!l.value[0] || strlen(l.value) >= sizeof c.ssid) return false;
            strcpy(c.ssid, l.value);
            c.join = true;
        } else if (is("pass")) {
            const size_t n = strlen(l.value);
            if (n && (n < 8 || n >= sizeof c.password)) return false;                              // 8 a 63 caracteres, ou une cle de 64
            strcpy(c.password, l.value);
            password = true;
        } else if (is("forget")) {
            if (says("wifi")) c.forget_wifi = true;
            else if (says("phones")) c.forget_phones = true;
            else if (says("all")) c.forget_all = true;
            else return false;
        } else return false;
    }
    if (password && !c.join) return false;
    out = c;
    return true;
}

}  // namespace qlock
