// Geometrie de l'affichage et langues. Les valeurs sont dans tables.cpp, ecrit par firmware/tools/gen_tables.py.
#pragma once
#include <stdint.h>

namespace qlock {

constexpr int ROWS = 10, COLS = 11, LETTERS = ROWS * COLS, PIXELS = LETTERS + 4;   // lettres, puis minutes +1 a +4
constexpr int STEPS = 288;                 // tranches de cinq minutes dans une journee
constexpr int WORDS_MAX = 8;

struct Word { uint8_t first, count; };     // premiere case (rangee x 11 + colonne) et nombre de cases

struct Language {
    const char *code, *name;
    const char* letters;                   // les 110 cases a la suite ; une apostrophe partage la case qui la precede
    const Word* words;
    const uint8_t (*phrases)[WORDS_MAX];   // rang dans words, plus 0x80 pour l'introduction ; 255 = fin
    Word am, pm;                           // sans case si la grille ne les porte pas
};

extern const char REVISION[];              // celle de common/design.toml
extern const uint8_t LED_ORDER[PIXELS];    // rang dans la chaine de LED
extern const Language LANGUAGES[];         // la premiere est celle de la facade decoupee
extern const int LANGUAGE_COUNT;

int find_language(const char* code);       // -1 si elle n'existe pas

}  // namespace qlock
