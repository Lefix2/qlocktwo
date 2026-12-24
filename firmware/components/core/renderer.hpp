// Compose chaque image : l'heure en fondu, l'animation derriere elle.
#pragma once
#include "effects.hpp"

namespace qlock {

struct Scene {
    Cells lit;                             // ce qui est ecrit
    Rgb color = {1, 1, 1};
    Cells accent;                          // seconde couleur : ligne du bas du code d'appairage
    Rgb accent_color = {1, 1, 1};
    float fade = 1.2f;                     // duree du fondu d'un mot a l'autre, en secondes
    Weather weather;
    float level = 0;                       // force de l'animation ; 0 = aucune
};

class Renderer {
public:
    explicit Renderer(uint32_t seed) : effects_(seed) {}
    void render(const Scene& scene, float dt, Frame& out);

private:
    Effects effects_;
    Layer layer_;
    Weather shown_;                        // animation en cours ; elle s'efface avant de laisser la place a une autre
    float level_ = 0;
    float on_[PIXELS] = {};                // avancement du fondu de chaque case
    Rgb color_[PIXELS] = {};
};

}  // namespace qlock
