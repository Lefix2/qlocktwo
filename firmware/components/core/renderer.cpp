#include "renderer.hpp"

namespace qlock {

Rgb from_srgb(uint32_t c) {
    const auto light = [](uint32_t v) {
        const float s = (float)(v & 0xFF) / 255;
        return s <= 0.04045f ? s / 12.92f : powf((s + 0.055f) / 1.055f, 2.4f);
    };
    return {light(c >> 16), light(c >> 8), light(c)};
}

void Renderer::render(const Scene& scene, float dt, Frame& out) {
    const Weather& want = scene.weather;
    const bool same = shown_.sky == want.sky && shown_.night == want.night;
    const float target = same && want.sky != Sky::none ? scene.level : 0;
    level_ = approach(level_, target, dt / 1.5f);
    if (same || level_ <= 0) shown_ = want;
    const Weather playing = level_ > 0 ? shown_ : Weather{};
    effects_.render(playing, scene.lit, dt, layer_);

    for (int i = 0; i < PIXELS; i++) {
        const bool accent = scene.accent.has(i), lit = accent || scene.lit.has(i);
        on_[i] = scene.fade > 0 ? approach(on_[i], lit ? 1.0f : 0.0f, dt / scene.fade) : lit ? 1.0f : 0.0f;
        if (lit) color_[i] = accent ? scene.accent_color : scene.color;
        const float on = on_[i] * on_[i];                  // fondu regulier pour l'oeil
        out.text[i] = color_[i] * on;
        out.glow[i] = {};
        if (i < LETTERS && level_ > 0) {
            const float gain = (layer_.gain[i] - 1) * level_;
            out.glow[i] = layer_.glow[i] * (level_ * (1 - on)) + out.text[i] * fmaxf(gain, 0);
            out.text[i] = out.text[i] * (1 + fminf(gain, 0));
        }
    }
    out.share = 0.15f * level_;
}

}  // namespace qlock
