// Liaison avec le telephone, en Bluetooth Low Energy. Un telephone s'appaire en recopiant un code a six chiffres que
// l'horloge affiche ; tout le reste passe par cette liaison chiffree. Le protocole est decrit dans README.md.
#pragma once
#include <stdint.h>

namespace bluetooth {

enum Topic : uint32_t { SETTINGS = 1, STATE = 2, NETWORKS = 4 };

void begin(const char* name);
void rename();                                             // le nom des reglages a change
void open(int seconds);                                    // accepte un nouveau telephone pendant ce temps ; 0 : referme
void forget_phones();
void changed(uint32_t topics);                             // previent les telephones relies qu'il y a du nouveau
int phones();                                              // telephones appaires

}  // namespace bluetooth
