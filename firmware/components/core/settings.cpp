#include "settings.hpp"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

namespace qlock {
namespace {

const char* const INTROS[] = {"always", "halves"};
const char* const SHOWS[] = {"off", "brief", "always"};
const char* const NIGHTS[] = {"same", "calm", "off"};

template <size_t N>
bool text(char (&out)[N], const char* value) {
    if (strlen(value) >= N) return false;
    strcpy(out, value);
    return true;
}

bool whole(int& out, const char* value, int low, int high) {
    char* end;
    const long v = strtol(value, &end, 10);
    if (end == value || *end || v < low || v > high) return false;
    out = (int)v;
    return true;
}

bool real(float& out, const char* value, float low, float high) {
    char* end;
    const double v = strtod(value, &end);
    if (end == value || *end || !(v >= (double)low && v <= (double)high)) return false;
    out = (float)v;
    return true;
}

template <class E, size_t N>
bool choice(E& out, const char* value, const char* const (&names)[N]) {
    for (size_t i = 0; i < N; i++)
        if (!strcmp(names[i], value)) { out = (E)i; return true; }
    return false;
}

bool apply_line(Settings& s, const Line& l) {
    const auto is = [&](const char* key) { return !strcmp(l.key, key); };
    if (is("name")) return l.value[0] && text(s.name, l.value);
    if (is("lang")) { const int i = find_language(l.value); if (i >= 0) s.language = i; return i >= 0; }
    if (is("intro")) return choice(s.intro, l.value, INTROS);
    if (is("color")) {
        char* end;
        const unsigned long v = strtoul(l.value, &end, 16);
        if (strlen(l.value) != 6 || *end || strchr("+-", l.value[0]) || v == 0) return false;
        s.color = (uint32_t)v;
        return true;
    }
    if (is("bright")) return whole(s.bright, l.value, 0, 100);
    if (is("low")) return whole(s.low, l.value, 1, 100);
    if (is("high")) return whole(s.high, l.value, 1, 100);
    if (is("day")) return real(s.day, l.value, 0.5f, 20000);
    if (is("show")) return choice(s.show, l.value, SHOWS);
    if (is("level")) return whole(s.level, l.value, 10, 100);
    if (is("night")) return choice(s.night, l.value, NIGHTS);
    if (is("from")) return whole(s.from, l.value, 0, 1439);
    if (is("to")) return whole(s.to, l.value, 0, 1439);
    if (is("lat")) return real(s.latitude, l.value, -90, 90);
    if (is("lon")) return real(s.longitude, l.value, -180, 180);
    if (is("place")) return text(s.place, l.value);
    if (is("zone")) return text(s.zone, l.value);
    if (is("tz")) return l.value[0] && text(s.tz, l.value);
    return true;                                           // cle d'une version plus recente : ignoree
}

}  // namespace

bool Settings::calm(int minute) const {
    if (night == Night::same || from == to) return false;
    return from < to ? minute >= from && minute < to : minute >= from || minute < to;
}

size_t write_settings(const Settings& s, char (&out)[SETTINGS_TEXT]) {
    const int n = snprintf(out, sizeof out,
        "name=%s\nlang=%s\nintro=%s\ncolor=%06lx\nbright=%d\nlow=%d\nhigh=%d\nday=%.1f\nshow=%s\nlevel=%d\nnight=%s\nfrom=%d\nto=%d\n"
        "lat=%.2f\nlon=%.2f\nplace=%s\nzone=%s\ntz=%s\n",
        s.name, LANGUAGES[s.language].code, INTROS[(int)s.intro], (unsigned long)s.color, s.bright, s.low, s.high, (double)s.day, SHOWS[(int)s.show],
        s.level, NIGHTS[(int)s.night], s.from, s.to, (double)s.latitude, (double)s.longitude, s.place, s.zone, s.tz);
    return n > 0 && (size_t)n < sizeof out ? (size_t)n : 0;
}

bool next_line(const char*& text, const char* end, Line& out) {
    const char* stop = (const char*)memchr(text, '\n', (size_t)(end - text));
    if (!stop) stop = end;
    const char* equal = (const char*)memchr(text, '=', (size_t)(stop - text));
    if (!equal || equal == text || (size_t)(equal - text) >= sizeof out.key || (size_t)(stop - equal) > sizeof out.value) return false;
    for (const char* c = text; c < stop; c++)
        if ((uint8_t)*c < 0x20 || *c == 0x7F) return false;            // ni caractere de controle ni octet nul
    memcpy(out.key, text, (size_t)(equal - text));
    out.key[equal - text] = 0;
    memcpy(out.value, equal + 1, (size_t)(stop - equal - 1));
    out.value[stop - equal - 1] = 0;
    text = stop < end ? stop + 1 : end;
    return true;
}

bool apply_settings(Settings& s, const char* text, size_t size) {
    Settings copy = s;
    const char* const end = text + size;
    Line line;
    while (text < end)
        if (!next_line(text, end, line) || !apply_line(copy, line)) return false;
    if (copy.low > copy.high) return false;
    s = copy;
    return true;
}

}  // namespace qlock
