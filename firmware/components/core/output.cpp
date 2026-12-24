#include "output.hpp"

namespace qlock {
namespace {

struct Duty { float led[4]; };                              // LED rouge, verte, bleue et blanche : parts de la pleine puissance
constexpr float MILLIAMPS[4] = {COLOR_MA, COLOR_MA, COLOR_MA, WHITE_MA};
constexpr int PLACE[4] = {1, 0, 2, 3};                      // la chaine attend vert, rouge, bleu, blanc

// Couleur sRGB -> quatre LED. La blanche donne tout ce qu'elle peut, les trois autres corrigent la teinte.
Duty mix(const Rgb& c, float level) {
    // Intensites et longueurs d'onde de la fiche SKC6812RGBW-NW, le blanc NEUTRAL de l'application tombant sur celui de la
    // LED (4150 K). A verifier sur la premiere horloge.
    static const float RGB[3][3] = {{1.388f, 0.803f, 0.092f}, {0.072f, 1.727f, 0.003f}, {0.010f, 0.043f, 0.590f}};
    static const float WHITE[3] = {2.178f, 1.622f, 0.497f};                 // la LED blanche, comptee dans les trois couleurs
    Duty d;
    float white = 1e9f;
    for (int k = 0; k < 3; k++) {
        d.led[k] = fmaxf(RGB[k][0] * c.r + RGB[k][1] * c.g + RGB[k][2] * c.b, 0);
        white = fminf(white, d.led[k] / WHITE[k]);
    }
    for (int k = 0; k < 3; k++) d.led[k] = fmaxf(d.led[k] - white * WHITE[k], 0) * level;
    d.led[3] = white * level;
    return d;
}

float current(const Duty& d) {
    float ma = 0;
    for (int k = 0; k < 4; k++) ma += d.led[k] * MILLIAMPS[k];
    return ma;
}

}  // namespace

float pack(const Frame& frame, float brightness, float budget_ma, uint8_t (&out)[PIXELS * 4]) {
    const float level = PEAK * brightness;
    float text = 0, glow = 0;
    for (int i = 0; i < PIXELS; i++) { text += current(mix(frame.text[i], level)); glow += current(mix(frame.glow[i], level)); }
    const float idle = LED_IDLE_MA * PIXELS, allowed = fmaxf(budget_ma - idle, 0);
    const float kt = text > allowed * (1 - frame.share) ? allowed * (1 - frame.share) / text : 1;
    const float rest = allowed - text * kt, kg = glow > rest ? rest / glow : 1;
    const float round = kt < 1 || kg < 1 ? 0 : 0.5f;       // a la limite, on arrondit vers le bas
    float drawn = 0;
    for (int i = 0; i < PIXELS; i++) {
        const Duty t = mix(frame.text[i], level), g = mix(frame.glow[i], level);
        float led[4], most = 1;
        for (int k = 0; k < 4; k++) { led[k] = t.led[k] * kt + g.led[k] * kg; most = fmaxf(most, led[k]); }
        for (int k = 0; k < 4; k++) {
            const uint8_t byte = (uint8_t)(led[k] / most * 255 + round);    // trop vive, une couleur s'assombrit sans changer de teinte
            out[4 * LED_ORDER[i] + PLACE[k]] = byte;
            drawn += (float)byte * MILLIAMPS[k];
        }
    }
    return idle + drawn / 255;
}

Supply read_supply(float cc1_v, float cc2_v) {              // seuils de la norme USB-C, cote appareil
    const float v = fmaxf(cc1_v, cc2_v);
    return v < 0.20f ? Supply::none : v < 0.66f ? Supply::usb : v < 1.23f ? Supply::medium : Supply::high;
}

float Budget::update(Supply supply, float bus_v, float dt) {
    // Part des LED dans 0,5 A, 1,5 A et 3 A, une fois servis l'ESP32 et ses pointes d'emission radio.
    const float limit = supply == Supply::high ? 2400 : supply == Supply::medium ? 1200 : 330;
    bus_ += (bus_v - bus_) * clamp01(dt / 0.2f);
    if (bus_ < 4.55f) share_ = fmaxf(share_ - 0.8f * dt, 0.1f);            // cable trop fin ou chargeur a bout : on reduit vite
    else if (bus_ > 4.70f) share_ = fminf(share_ + 0.02f * dt, 1);         // et on revient lentement
    ma_ = limit * share_;
    return ma_;
}

float AutoBrightness::update(float lux, float day, float low, float high, float dt) {
    const float dark = day / 2000;                          // l'oeil suit les rapports de lumiere : echelle logarithmique
    const float t = clamp01(logf(fmaxf(lux, dark) / dark) / logf(day / dark));
    const float want = low * powf(high / low, t);
    if (level_ < 0) level_ = want;
    const float ratio = want / level_;
    if (ratio > 1.06f || ratio < 0.94f || t <= 0 || t >= 1) level_ *= powf(ratio, clamp01(dt / 1.5f));
    return level_;
}

}  // namespace qlock
