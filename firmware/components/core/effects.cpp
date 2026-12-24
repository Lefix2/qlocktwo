#include "effects.hpp"

#include <math.h>

namespace qlock {
namespace {

const Rgb SUN = {1.0f, 0.76f, 0.40f}, STAR = {0.80f, 0.90f, 1.0f}, CLOUD = {0.70f, 0.80f, 1.0f}, FOG = {0.82f, 0.88f, 1.0f};
const Rgb RAIN = {0.22f, 0.50f, 1.0f}, ICE = {0.70f, 0.88f, 1.0f}, SNOW = {0.88f, 0.95f, 1.0f}, FLASH = {0.78f, 0.82f, 1.0f};

float hash(int x, int y) {
    uint32_t h = (uint32_t)x * 374761393u + (uint32_t)y * 668265263u;
    h = (h ^ h >> 13) * 1274126177u;
    return (float)((h ^ h >> 16) & 0xFFFF) / 65535.0f;
}

constexpr int LAP = 256;                               // le bruit se repete au bout de 256 cases, sans raccord

// Defilement ramene dans un tour : en `float` et sans cela, il saccaderait puis se figerait apres quelques jours de marche.
float lap(double x) { return (float)(x - LAP * floor(x / LAP)); }

float noise(float x, float y) {                        // bruit continu, de 0 a 1
    const float fx = floorf(x), fy = floorf(y), u = smooth(0, 1, x - fx), v = smooth(0, 1, y - fy);
    const int i = (int)fx & (LAP - 1), j = (int)fy & (LAP - 1), k = (i + 1) & (LAP - 1), l = (j + 1) & (LAP - 1);
    const float a = hash(i, j) + (hash(k, j) - hash(i, j)) * u, b = hash(i, l) + (hash(k, l) - hash(i, l)) * u;
    return a + (b - a) * v;
}

float bump(float x, float width) { return expf(-(x / width) * (x / width)); }

}  // namespace

void Effects::restart(const Weather& w) {
    wait_ = 1.5f;
    glint_ = -4;
    spark_ = -1;
    for (Drop& d : drops_) d = {rng_.uniform(0, COLS), rng_.uniform(-ROWS, ROWS), 0, 0, 0};
    for (Star& s : stars_) s = {rng_.below(LETTERS), rng_.uniform(0, 5), 5, 0};
    bolt_ = {};
    bolt_.wait = rng_.uniform(1.5f, 4);
    bolt_.age = 10;
    sky_ = w.sky;
    night_ = w.night;
}

void Effects::render(const Weather& w, const Cells& lit, float dt, Layer& out) {
    for (int i = 0; i < LETTERS; i++) { out.glow[i] = {}; out.gain[i] = 1; }
    if (w.sky != sky_ || w.night != night_) restart(w);
    t_ += (double)dt;
    drift_ += (double)(dt * (0.22f + 1.1f * w.wind));
    switch (w.sky) {
        case Sky::none: break;
        case Sky::clear: w.night ? stars(w, dt, out, STARS) : glints(w, lit, dt, out, 9); break;
        case Sky::scattered:
            clouds(w, out, 0.7f);
            w.night ? stars(w, dt, out, STARS / 2) : glints(w, lit, dt, out, 22);
            break;
        case Sky::clouds: clouds(w, out, 1); break;
        case Sky::fog: fog(w, out); break;
        case Sky::rain: rain(w, dt, out); break;
        case Sky::snow: snow(w, dt, out); break;
        case Sky::storm: rain(w, dt, out); break;
    }
    for (Rgb& c : out.glow) {                              // gouttes ou flocons superposes : l'heure reste devant
        const float l = 0.2126f * c.r + 0.7152f * c.g + 0.0722f * c.b;
        if (l > 0.36f) c = c * (0.36f / l);
    }
    if (w.sky == Sky::storm) lightning(w, dt, out);
}

// Un reflet passe en biais sur la plaque, suivi d'un second plus fin, comme sur une vitre ; entre deux passages,
// une lettre de l'heure scintille de temps en temps.
void Effects::glints(const Weather& w, const Cells& lit, float dt, Layer& out, float every) {
    if (wait_ > 0) {
        wait_ -= dt;
        glint_ = -4;
    } else {
        glint_ += 9.5f * dt;
        if (glint_ > 19) wait_ = rng_.uniform(0.6f, 1.4f) * every;
    }
    if (spark_ < 0 && rng_.uniform(0, 1) < dt * 0.35f * w.strength) {
        const int cell = rng_.below(LETTERS);
        if (lit.has(cell)) { spark_ = cell; spark_age_ = 0; }
    }
    if (spark_ >= 0) {
        spark_age_ += dt / 0.55f;
        if (spark_age_ >= 1) spark_ = -1;
        else out.gain[spark_] += 0.8f * sinf(3.1416f * spark_age_) * sinf(3.1416f * spark_age_);
    }
    if (wait_ > 0) return;
    for (int i = 0; i < LETTERS; i++) {
        const float s = 0.90f * (i % COLS) + 0.44f * (i / COLS) - glint_;
        const float shine = bump(s, 1.25f) + 0.4f * bump(s + 3.1f, 0.6f);
        out.gain[i] += 0.9f * shine * w.strength;
        out.glow[i] += SUN * (0.34f * shine * w.strength);
    }
}

void Effects::stars(const Weather&, float dt, Layer& out, int count) {
    for (int k = 0; k < count; k++) {
        Star& s = stars_[k];
        s.age += dt;
        if (s.age >= s.life) s = {rng_.below(LETTERS), 0, rng_.uniform(4, 11), rng_.uniform(0.06f, 0.30f)};
        const float rise = sinf(3.1416f * s.age / s.life);
        out.glow[s.cell] += STAR * (s.light * rise * (0.8f + 0.2f * sinf(5.3f * s.age + (float)k)));
    }
}

void Effects::clouds(const Weather& w, Layer& out, float amount) {
    const float xa = lap(-0.30 * drift_), ya = lap(0.02 * t_), xb = lap(-0.72 * drift_), yb = lap(-0.03 * t_);
    for (int i = 0; i < LETTERS; i++) {
        const float x = (float)(i % COLS), y = (float)(i / COLS);
        const float n = 0.66f * noise(0.30f * x + xa, 0.42f * y + ya) + 0.34f * noise(0.72f * x + xb, 0.95f * y + yb);
        const float c = smooth(0.44f, 0.80f, n) * amount;
        out.glow[i] += CLOUD * (c * (0.10f + 0.10f * w.strength));
        out.gain[i] *= 1 - 0.30f * c * w.strength;
    }
}

void Effects::fog(const Weather& w, Layer& out) {
    const float xa = lap(0.05 * t_ - 0.10 * drift_), ya = lap(0.04 * t_), xb = lap(-0.12 * drift_ + 20), yb = lap(-0.05 * t_);
    for (int i = 0; i < LETTERS; i++) {
        const float x = (float)(i % COLS), y = (float)(i / COLS);
        const float n = noise(0.17f * x + xa, 0.34f * y + ya), low = 0.55f + 0.45f * y / (ROWS - 1);
        out.glow[i] += FOG * ((0.03f + 0.15f * n * n) * low * w.strength);
        out.gain[i] *= 1 - 0.45f * w.strength * smooth(0.35f, 0.85f, noise(0.2f * x + xb, 0.3f * y + yb));
    }
}

void Effects::rain(const Weather& w, float dt, Layer& out) {
    const float slant = 0.55f * w.wind;                    // colonnes par rangee ; penchee, la pluie vient de plus loin
    const int count = (int)((3 + 18 * w.strength) * (1 + slant * ROWS / COLS));
    for (int k = 0; k < count; k++) {
        Drop& d = drops_[k];
        if (d.wait > 0) { d.wait -= dt; continue; }
        if (d.light == 0 || d.y > ROWS + 2.5f) {
            const bool first = d.light == 0;               // au debut, les gouttes sont deja reparties sur la hauteur
            d.light = rng_.uniform(0.5f, 1) * (0.28f + 0.16f * w.strength);
            d.speed = rng_.uniform(0.8f, 1.2f) * (7 + 6 * w.strength);
            d.x = (float)rng_.below(COLS + (int)(slant * ROWS)) - slant * ROWS;
            if (!first) { d.y = -1; d.wait = rng_.uniform(0, 0.9f) * (1.2f - w.strength); }
        }
        d.y += d.speed * dt;
        d.x += slant * d.speed * dt;
        const int col = (int)lroundf(d.x);
        if (col < 0 || col >= COLS) continue;
        for (int row = 0; row < ROWS; row++) {
            const float behind = d.y - (float)row;         // la goutte laisse une trainee au-dessus d'elle
            const float l = behind < 0 ? 1 + behind : expf(-behind / (w.ice ? 0.35f : 0.85f));
            if (l > 0.02f) out.glow[row * COLS + col] += (w.ice ? ICE : RAIN) * (d.light * l);
        }
    }
}

void Effects::snow(const Weather& w, float dt, Layer& out) {
    constexpr float SWAY = 0.55f;                          // balancement, en colonnes
    const int count = 5 + (int)(16 * w.strength);
    const float phase = (float)fmod(1.3 * t_, 6.283185307179586);
    for (int k = 0; k < count; k++) {
        Drop& d = drops_[k];
        if (d.light == 0 || d.y > ROWS) {
            if (d.light != 0) d.y = -1;
            d.light = rng_.uniform(0.10f, 0.30f);
            d.speed = rng_.uniform(0.7f, 1.5f);
            d.x = rng_.uniform(0, COLS);
        }
        d.y += d.speed * dt;
        d.x += 1.6f * w.wind * dt;
        if (d.x > COLS + SWAY) d.x -= COLS + 1 + 2 * SWAY;     // sorti a droite, il revient par la gauche
        const float x = d.x + SWAY * sinf(phase + 2.1f * (float)k), y = d.y;
        const int c = (int)floorf(x), r = (int)floorf(y);
        const float u = x - (float)c, v = y - (float)r;
        for (int j = 0; j < 4; j++) {                      // le flocon se partage entre les quatre lettres qui l'entourent
            const int col = c + (j & 1), row = r + (j >> 1);
            const float share = (j & 1 ? u : 1 - u) * (j >> 1 ? v : 1 - v);
            if (col >= 0 && col < COLS && row >= 0 && row < ROWS) out.glow[row * COLS + col] += SNOW * (d.light * share);
        }
    }
}

void Effects::strike(const Weather& w) {
    bolt_.visible = rng_.uniform(0, 1) < 0.65f;            // sinon l'eclair est au loin : seul le ciel s'eclaire
    bolt_.rows = 6 + rng_.below(ROWS - 5);
    int col = 1 + rng_.below(COLS - 2);
    bolt_.centre = (float)col;
    for (int r = 0; r < ROWS; r++) {
        bolt_.col[r] = (uint8_t)col;
        col += rng_.below(3) - 1;
        col = col < 0 ? 0 : col > COLS - 1 ? COLS - 1 : col;
    }
    bolt_.age = 0;
    bolt_.wait = rng_.uniform(4, 14) * (1.3f - 0.6f * w.strength);
}

// Deux flashs par eclair et pres de quatre secondes au moins entre deux eclairs : loin des trois flashs par
// seconde a ne pas depasser pour les personnes photosensibles.
void Effects::lightning(const Weather& w, float dt, Layer& out) {
    bolt_.age += dt;
    if (bolt_.age > 1 && (bolt_.wait -= dt) <= 0) strike(w);
    const float a = bolt_.age;
    if (a > 1) return;
    const float light = a < 0.07f ? 1 : a < 0.14f ? 0.12f : expf(-(a - 0.14f) / 0.16f);
    for (int i = 0; i < LETTERS; i++) {
        const float d = fabsf((float)(i % COLS) - bolt_.centre);
        out.glow[i] += FLASH * (0.22f * light * expf(-d / 5));
    }
    if (!bolt_.visible) return;
    for (int r = 0; r < bolt_.rows; r++) out.glow[r * COLS + bolt_.col[r]] += FLASH * (1.1f * light);
}

}  // namespace qlock
