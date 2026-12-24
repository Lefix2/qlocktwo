#include "panel.hpp"

namespace qlock {
namespace {

constexpr float HOLD = 3;                  // appui long, en secondes
constexpr int LEVELS[] = {100, 60, 30, 10};    // maximale, normale, moyenne, faible, puis automatique
constexpr float PAIRING = 120, CODE = 60, CHOICE = 60, BRIEF = 20, AWAKE = 30;
const Rgb BLUE = {0.10f, 0.32f, 1.0f}, WHITE = {1, 1, 1}, AMBER = {1.0f, 0.42f, 0.06f};

}  // namespace

Gesture Buttons::update(uint8_t pressed, float dt) {
    same_ = pressed == last_ ? same_ + dt : 0;
    last_ = pressed;
    if (same_ < 0.025f) return Gesture::none;              // rebonds
    if (pressed != down_) held_ = 0;
    down_ = pressed;
    if (!pressed) {
        const uint8_t seen = done_ ? 0 : seen_;
        seen_ = 0;
        done_ = false;
        switch (seen) {
            case LIGHT: return Gesture::light;
            case ONE: return Gesture::one;
            case FIVE: return Gesture::five;
            case SIXTY: return Gesture::sixty;
            default: return Gesture::none;                 // deux boutons relaches trop tot
        }
    }
    seen_ |= pressed;
    held_ += dt;
    if (done_ || held_ < HOLD) return Gesture::none;
    done_ = true;
    switch (pressed) {
        case LIGHT: return Gesture::light_held;
        case SIXTY: return Gesture::sixty_held;
        case LIGHT | SIXTY: return Gesture::light_sixty_held;
        case FIVE | SIXTY: return Gesture::five_sixty_held;
        default: return Gesture::none;
    }
}

Requests Panel::gesture(Gesture g, const Now& now, Settings& s) {
    Requests out;
    if (g == Gesture::none) return out;
    if (dark(now, s)) { awake_ = AWAKE; return out; }
    if (view_ == View::language) {
        if (g == Gesture::light) { language_ = (language_ + 1) % LANGUAGE_COUNT; left_ = CHOICE; }
        if (g == Gesture::sixty) { s.language = language_; out.save = true; open(View::time, 0); }
        return out;
    }
    if (view_ != View::time) {                             // n'importe quel bouton ramene a l'heure
        out.close_pairing = view_ == View::pairing || view_ == View::code;
        open(View::time, 0);
        return out;
    }
    switch (g) {
        case Gesture::light: {
            int next = 0;                                  // apres « faible » vient « automatique »
            for (int level : LEVELS)
                if (s.bright == 0 || level < s.bright) { next = level; break; }
            s.bright = next;
            if (!next) blink_ = 1.2f;
            out.save = true;
            break;
        }
        case Gesture::one:
        case Gesture::five:
        case Gesture::sixty:
            if (now.known && now.automatic) { blink_ = 1.2f; break; }
            out.add_minutes = g == Gesture::one ? 1 : g == Gesture::five ? 5 : 60;
            out.zero_seconds = g == Gesture::one;
            if (g == Gesture::sixty) half_day_ = 4;
            break;
        case Gesture::light_held: open(View::seconds, 1e9f); break;
        case Gesture::sixty_held:
            s.intro = s.intro == Intro::always ? Intro::halves : Intro::always;
            out.save = true;
            break;
        case Gesture::light_sixty_held: language_ = s.language; open(View::language, CHOICE); break;
        case Gesture::five_sixty_held: out.open_pairing = true; break;
        case Gesture::none: break;
    }
    return out;
}

void Panel::update(float dt) {
    age_ = view_ == View::time ? fmodf(age_ + dt, 1) : age_ + dt;             // cette vue-la dure des mois : seule la seconde y compte
    blink_ = fmaxf(blink_ - dt, 0);
    half_day_ = fmaxf(half_day_ - dt, 0);
    trial_ = fmaxf(trial_ - dt, 0);
    awake_ = fmaxf(awake_ - dt, 0);
    if (view_ != View::time && (left_ -= dt) <= 0) open(View::time, 0);
}

void Panel::show_pairing(bool on) {
    if (on) open(View::pairing, PAIRING);
    else if (view_ == View::pairing || view_ == View::code) open(View::time, 0);
}

void Panel::show_code(uint32_t code) { code_ = code; open(View::code, CODE); }

void Panel::show_result(bool paired) {
    if (paired) open(View::done, 2.5f);
    else show_pairing(false);
}

void Panel::show_test() { open(View::test, 8); }

void Panel::try_weather(const Weather& weather, float seconds) { trial_weather_ = weather; trial_ = seconds; open(View::time, 0); }

bool Panel::dark(const Now& now, const Settings& s) const {
    return view_ == View::time && trial_ <= 0 && awake_ <= 0 && now.known && s.night == Night::off && s.calm(now.hour * 60 + now.minute);
}

void Panel::compose(const Now& now, const Settings& s, const Weather& weather, Scene& out) const {
    out = Scene{};
    out.color = from_srgb(s.color);
    const Language& language = LANGUAGES[view_ == View::language ? language_ : s.language];
    switch (view_) {
        case View::time: break;
        case View::seconds:
            if (now.known) { out.lit = big((char)('0' + now.second / 10), (char)('0' + now.second % 10)); for (int k = 0; k < now.minute % 5; k++) out.lit.set(LETTERS + k); }
            out.fade = 0.15f;
            return;
        case View::language: out.lit = big(language.code[0], language.code[1]); out.fade = 0.3f; return;
        case View::pairing:
            out.lit = bluetooth_mark();
            out.color = BLUE * (0.65f + 0.35f * cosf(3.1416f * age_));
            out.fade = 0.4f;
            return;
        case View::code:
            out.lit = code_line(code_, 0);
            out.accent = code_line(code_, 1);
            out.color = WHITE * (0.6f + 0.4f * cosf(1.6f * age_));             // chaque ligne ressort a son tour
            out.accent_color = AMBER * (0.6f - 0.4f * cosf(1.6f * age_));
            out.fade = 0.3f;
            return;
        case View::done: out.lit = big('O', 'K'); out.fade = 0.4f; return;
        case View::test: {
            static const Rgb MARKS[4] = {{1, 0, 0}, {0, 1, 0}, {0, 0, 1}, from_srgb(NEUTRAL)};
            for (int i = 0; i < PIXELS; i++) out.lit.set(i);
            out.color = MARKS[(int)(age_ / 2) & 3];
            out.fade = 0;
            return;
        }
    }
    if (!now.known) {                                      // comme l'originale tant qu'elle cherche l'heure
        if (age_ < 0.5f) for (int k = 0; k < 4; k++) out.lit.set(LETTERS + k);
        out.fade = 0.1f;
    } else if (!dark(now, s)) {
        out.lit = phrase(language, now.hour, now.minute, s.intro);
        const int count = blink_ > 0 ? (fmodf(blink_, 0.6f) > 0.3f ? 4 : 0) : now.minute % 5;
        for (int k = 0; k < count; k++) out.lit.set(LETTERS + k);
        if (half_day_ > 0) out.lit.set(now.hour < 12 ? language.am : language.pm);
        if (blink_ > 0 || half_day_ > 0) out.fade = 0.1f;
    }
    if (trial_ > 0) {
        out.weather = trial_weather_;
        out.level = (float)s.level / 100;
        return;
    }
    const bool calm = now.known && s.calm(now.hour * 60 + now.minute);
    const bool moment = s.show == Show::always || (s.show == Show::brief && now.minute % 5 == 0 && now.second < (int)BRIEF);
    out.weather = weather;
    out.level = now.known && !calm && moment ? (float)s.level / 100 : 0;
}

}  // namespace qlock
