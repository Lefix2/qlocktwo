// Le coeur du programme pour un navigateur : la page du projet et l'application montrent l'horloge telle qu'elle sera.
// Compile par firmware/tools/moteur.py, utilise par app/moteur.js.
#include <string.h>

#include "panel.hpp"
#include "weather.hpp"

using namespace qlock;

namespace {
char text[SETTINGS_TEXT];
Settings settings;
Panel panel;
Renderer renderer(20261224);
Weather weather;
Now now;
float light[PIXELS * 3];
}  // namespace

#define EXPORT(name) extern "C" __attribute__((export_name(#name)))

EXPORT(text_at) char* text_at() { return text; }                                        // echange de textes avec la page
EXPORT(settings_apply) int settings_apply(int size) { return apply_settings(settings, text, (size_t)size); }
EXPORT(settings_text) int settings_text() { return (int)write_settings(settings, text); }

EXPORT(language_text) int language_text(int i) {                                              // code, nom et lettres d'une langue
    if (i < 0 || i >= LANGUAGE_COUNT) return 0;
    const Language& l = LANGUAGES[i];
    strcpy(text, l.code);
    strcat(strcat(text, "\n"), l.name);
    strcat(strcat(text, "\n"), l.letters);
    return (int)strlen(text);
}
EXPORT(intro_word) int intro_word(int i, int k) {                                             // mots de « IL EST » : premiere case x 256 + nombre
    const uint8_t w = LANGUAGES[i].phrases[0][k];
    return w != 255 && w & 0x80 ? LANGUAGES[i].words[w & 0x7F].first * 256 + LANGUAGES[i].words[w & 0x7F].count : 0;
}

EXPORT(set_time) void set_time(int hour, int minute, int second) { now = {hour >= 0, true, hour, minute, second}; }
EXPORT(set_weather) void set_weather(int sky, float strength, float wind, int night, int ice) { weather = {(Sky)sky, strength, wind, night != 0, ice != 0}; }
EXPORT(set_report) void set_report(int code, float wind, int day) { weather = classify({code, 0, wind, day != 0}); }
EXPORT(try_weather) void try_weather(int sky, float strength, float wind, int night, int ice, float seconds) { panel.try_weather({(Sky)sky, strength, wind, night != 0, ice != 0}, seconds); }
EXPORT(show_code) void show_code(int code) { code < 0 ? panel.show_result(code == -1) : panel.show_code((uint32_t)code); }

EXPORT(render) const float* render(float dt) {                                         // rouge, vert, bleu de chaque case, lineaires
    Scene scene;
    Frame frame;
    panel.update(dt);
    panel.compose(now, settings, weather, scene);
    renderer.render(scene, dt, frame);
    for (int i = 0; i < PIXELS; i++) {
        const Rgb c = frame.text[i] + frame.glow[i];
        light[3 * i] = c.r;
        light[3 * i + 1] = c.g;
        light[3 * i + 2] = c.b;
    }
    return light;
}
