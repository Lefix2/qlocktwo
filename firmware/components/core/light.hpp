// Lumiere de chaque case, en valeurs lineaires : 1 est celle d'une lettre de l'heure, blanche.
#pragma once
#include <math.h>

#include "tables.hpp"

namespace qlock {

struct Rgb {
    float r = 0, g = 0, b = 0;
    Rgb operator*(float k) const { return {r * k, g * k, b * k}; }
    Rgb operator+(const Rgb& o) const { return {r + o.r, g + o.g, b + o.b}; }
    Rgb& operator+=(const Rgb& o) { r += o.r; g += o.g; b += o.b; return *this; }
};

struct Frame {
    Rgb text[PIXELS];                      // l'heure
    Rgb glow[PIXELS];                      // ce que l'animation y ajoute
    float share = 0;                       // part du courant reservee a l'animation, si le chargeur est juste
};

Rgb from_srgb(uint32_t rrggbb);            // couleur d'un selecteur de couleurs -> lumiere
constexpr uint32_t NEUTRAL = 0xFFF3E2;     // le blanc neutre : seule la LED blanche s'allume

inline float clamp01(float x) { return x < 0 ? 0 : x > 1 ? 1 : x; }
inline float smooth(float a, float b, float x) { x = clamp01((x - a) / (b - a)); return x * x * (3 - 2 * x); }
inline float approach(float x, float target, float step) { return x < target ? fminf(x + step, target) : fmaxf(x - step, target); }

class Random {                             // xorshift32 : la meme graine redonne la meme animation
public:
    explicit Random(uint32_t seed) : s_(seed ? seed : 1) {}
    uint32_t next() { s_ ^= s_ << 13; s_ ^= s_ >> 17; s_ ^= s_ << 5; return s_; }
    float uniform(float a, float b) { return a + (b - a) * (float)(next() >> 8) * (1.0f / 16777216.0f); }
    int below(int n) { return (int)(next() % (uint32_t)n); }

private:
    uint32_t s_;
};

}  // namespace qlock
