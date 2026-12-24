// De la lumiere aux LED : couleurs, luminosite, courant.
#pragma once
#include "light.hpp"

namespace qlock {

constexpr float PEAK = 0.75f;              // part de la pleine puissance donnee a l'heure ; le reste sert aux reflets
constexpr float LED_MA = 12;               // courant d'une couleur a pleine puissance (fiche WS2812B-V6)
constexpr float LED_IDLE_MA = 0.5f;        // circuit interne d'une LED sous tension (ordre de grandeur, absent de la fiche)

// Remplit les octets a envoyer (vert, rouge, bleu, dans l'ordre de la chaine) et renvoie le courant estime, en mA.
// Jamais plus de `budget_ma` : l'animation est assombrie la premiere, l'heure ne tremble pas quand un eclair passe.
float pack(const Frame& frame, float brightness, float budget_ma, uint8_t (&out)[PIXELS * 3]);

// Ce que les LED peuvent prendre. L'annonce du chargeur se lit sur les broches CC de la prise USB-C.
enum class Supply : uint8_t { none, usb, medium, high };    // rien, USB par defaut, 1,5 A, 3 A
Supply read_supply(float cc1_v, float cc2_v);

class Budget {                             // courant laisse aux LED ; se reduit si le +5 V flechit
public:
    float update(Supply supply, float bus_v, float dt);
    float milliamps() const { return ma_; }
    float bus() const { return bus_; }

private:
    float share_ = 1, ma_ = 300, bus_ = 5;
};

// Luminosite automatique : la lumiere mesuree au dos de l'horloge, sur le mur.
class AutoBrightness {
public:
    // `day` : lumiere mesuree en plein jour ; `low`, `high` : luminosite dans le noir et en plein jour (0 a 1)
    float update(float lux, float day, float low, float high, float dt);

private:
    float level_ = -1;
};

}  // namespace qlock
