// La carte, vue du programme. Deux versions : celle de l'ESP32 et celle de l'emulateur (CONFIG_QLOCK_EMULATED).
#pragma once
#include "output.hpp"
#include "sensors.hpp"

namespace board {

void begin();

uint8_t buttons();                                         // boutons enfonces : somme de qlock::Button
struct Power { float cc1, cc2, bus; };                     // annonce du chargeur et +5 V, en volts
Power power();

qlock::Bus& clock_chip();
qlock::Bus& light_sensor();

void leds(const uint8_t (&bytes)[qlock::PIXELS * 3]);      // met les LED sous tension au besoin, puis envoie l'image
void leds_off();                                           // coupe leur alimentation
bool chain();                                              // la derniere image est ressortie au bout de la chaine
void pilot(bool on);                                       // temoin, au dos de la carte

}  // namespace board
