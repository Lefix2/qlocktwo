// Ce que l'horloge allume : phrases, grands caracteres, code d'appairage.
#pragma once
#include "tables.hpp"

namespace qlock {

struct Cells {
    uint32_t bits[4] = {};

    void set(int i) { bits[i >> 5] |= 1u << (i & 31); }
    void set(const Word& w) { for (int k = 0; k < w.count; k++) set(w.first + k); }
    bool has(int i) const { return bits[i >> 5] >> (i & 31) & 1; }
    bool empty() const { return !(bits[0] | bits[1] | bits[2] | bits[3]); }
    bool operator==(const Cells& o) const { return bits[0] == o.bits[0] && bits[1] == o.bits[1] && bits[2] == o.bits[2] && bits[3] == o.bits[3]; }
    bool operator!=(const Cells& o) const { return !(*this == o); }
};

enum class Intro : uint8_t { always, halves };        // « IL EST » : toujours, ou aux heures et aux demies seulement

Cells phrase(const Language& language, int hour, int minute, Intro intro);
Cells dots(int minute);                                // points des angles : minutes au-dela de la phrase
Cells big(char left, char right);                      // deux grands caracteres, chiffres ou capitales
Cells code_line(uint32_t code, int line);              // code a six chiffres : ligne du haut (0), du bas (1)
Cells bluetooth_mark();

}  // namespace qlock
