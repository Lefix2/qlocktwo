// Animations du temps qu'il fait. Elles eclairent les lettres eteintes et jouent a peine sur celles de l'heure,
// qui reste lisible a tout moment.
#pragma once
#include "cells.hpp"
#include "light.hpp"
#include "weather.hpp"

namespace qlock {

struct Layer {
    Rgb glow[LETTERS];                     // lumiere des lettres eteintes
    float gain[LETTERS];                   // ce que l'effet fait aux lettres de l'heure ; 1 = rien
};

class Effects {
public:
    explicit Effects(uint32_t seed) : rng_(seed) {}
    void render(const Weather& weather, const Cells& lit, float dt, Layer& out);

private:
    struct Drop { float x, y, speed, light, wait; };
    struct Star { int cell; float age, life, light; };
    struct Bolt { uint8_t col[ROWS]; int rows; float age, wait, centre; bool visible; };

    void glints(const Weather& w, const Cells& lit, float dt, Layer& out, float every);
    void stars(const Weather& w, float dt, Layer& out, int count);
    void clouds(const Weather& w, Layer& out, float amount);
    void fog(const Weather& w, Layer& out);
    void rain(const Weather& w, float dt, Layer& out);
    void snow(const Weather& w, float dt, Layer& out);
    void lightning(const Weather& w, float dt, Layer& out);
    void restart(const Weather& w);
    void strike(const Weather& w);

    static constexpr int DROPS = 32, STARS = 13;
    Random rng_;
    Sky sky_ = Sky::none;
    bool night_ = false;
    double t_ = 0, drift_ = 0;             // temps ecoule, chemin fait par les nuages (colonnes) ; l'horloge reste allumee des mois
    float glint_ = 0, wait_ = 0;           // position du reflet, attente avant le suivant
    int spark_ = -1;                       // lettre de l'heure qui scintille
    float spark_age_ = 0;
    Drop drops_[DROPS] = {};
    Star stars_[STARS] = {};
    Bolt bolt_ = {};
};

}  // namespace qlock
