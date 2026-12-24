// Ce que montre l'horloge et ce que font ses quatre boutons, avec les gestes de l'originale.
#pragma once
#include "renderer.hpp"
#include "settings.hpp"

namespace qlock {

enum Button : uint8_t { LIGHT = 1, ONE = 2, FIVE = 4, SIXTY = 8 };
enum class Gesture : uint8_t { none, light, one, five, sixty, light_held, sixty_held, light_sixty_held, five_sixty_held };

class Buttons {
public:
    Gesture update(uint8_t pressed, float dt);     // a appeler toutes les 10 ms environ ; `pressed` : somme de Button

private:
    uint8_t last_ = 0, down_ = 0, seen_ = 0;
    float same_ = 0, held_ = 0;
    bool done_ = false;
};

struct Now {
    bool known = false;                    // faux tant que personne n'a donne l'heure
    bool automatic = false;                // l'heure vient d'Internet : les boutons ne la reglent plus
    int hour = 0, minute = 0, second = 0;
};

struct Requests {                          // ce que le panneau demande au reste du programme
    bool save = false;                     // les reglages ont change
    bool open_pairing = false, close_pairing = false;
    bool zero_seconds = false;
    int add_minutes = 0;
};

class Panel {
public:
    enum class View : uint8_t { time, seconds, language, pairing, code, done, test };

    Requests gesture(Gesture g, const Now& now, Settings& settings);
    void update(float dt);

    void show_pairing(bool open);          // appairage ouvert ou referme
    void show_code(uint32_t code);         // code a recopier sur le telephone
    void show_result(bool paired);
    void show_test();                      // rouge, vert, bleu puis blanc sur toutes les LED
    void try_weather(const Weather& weather, float seconds);

    View view() const { return view_; }
    bool dark(const Now& now, const Settings& settings) const;     // heures calmes, LED eteintes
    void compose(const Now& now, const Settings& settings, const Weather& weather, Scene& out) const;

private:
    void open(View view, float seconds) { view_ = view; left_ = seconds; age_ = 0; }

    View view_ = View::time;
    float age_ = 0, left_ = 0;             // temps passe dans la vue (dans la seconde, pour l'heure), temps restant
    float blink_ = 0;                      // les points des angles s'allument : mode automatique
    float half_day_ = 0;                   // AM ou PM pendant le reglage de l'heure
    float awake_ = 0;                      // LED eteintes la nuit : un appui rallume l'heure un moment
    float trial_ = 0;                      // essai d'une animation depuis l'application
    Weather trial_weather_;
    uint32_t code_ = 0;
    int language_ = 0;
};

}  // namespace qlock
