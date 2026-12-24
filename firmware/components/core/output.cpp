#include "output.hpp"

namespace qlock {

float pack(const Frame& frame, float brightness, float budget_ma, uint8_t (&out)[PIXELS * 3]) {
    // Couleurs sRGB -> rapports cycliques des trois LED, d'apres leurs intensites et longueurs d'onde (fiche
    // WS2812B-V6) : a commande egale, le blanc serait tres bleu. A verifier sur la premiere horloge.
    static const float M[3][3] = {{0.568f, 0.391f, 0.041f}, {0.049f, 0.772f, 0.000f}, {0.003f, -0.003f, 0.281f}};
    const auto duty = [&](const Rgb& c, int k) { return fmaxf(M[k][0] * c.r + M[k][1] * c.g + M[k][2] * c.b, 0) * PEAK * brightness; };
    float text = 0, glow = 0;
    for (int i = 0; i < PIXELS; i++)
        for (int k = 0; k < 3; k++) { text += duty(frame.text[i], k) * LED_MA; glow += duty(frame.glow[i], k) * LED_MA; }
    const float idle = LED_IDLE_MA * PIXELS, allowed = fmaxf(budget_ma - idle, 0);
    const float kt = text > allowed * (1 - frame.share) ? allowed * (1 - frame.share) / text : 1;
    const float rest = allowed - text * kt, kg = glow > rest ? rest / glow : 1;
    const float round = kt < 1 || kg < 1 ? 0 : 0.5f;       // a la limite, on arrondit vers le bas
    float drawn = 0;
    for (int i = 0; i < PIXELS; i++) {
        uint8_t* grb = out + 3 * LED_ORDER[i];
        for (int k = 0; k < 3; k++) {
            const uint8_t byte = (uint8_t)(clamp01(duty(frame.text[i], k) * kt + duty(frame.glow[i], k) * kg) * 255 + round);
            grb[k == 0 ? 1 : k == 1 ? 0 : 2] = byte;
            drawn += (float)byte;
        }
    }
    return idle + drawn * (LED_MA / 255);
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
