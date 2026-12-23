// Genere par firmware/tools/gen_ledmap.py depuis common/design.toml -- ne pas modifier.
#pragma once
#include <stdint.h>

#define QLOCK_LED_COUNT 114
#define QLOCK_ROWS 10
#define QLOCK_COLS 11

// Index de LED de chaque lettre [rangee][colonne], rangee 0 en haut, colonne 0 a gauche.
static const uint8_t QLOCK_LETTER_LED[QLOCK_ROWS][QLOCK_COLS] = {
    {  0,   1,   2,   3,   4,   5,   6,   7,   8,   9,  10},  // ILNESTODEUX
    { 21,  20,  19,  18,  17,  16,  15,  14,  13,  12,  11},  // QUATRETROIS
    { 22,  23,  24,  25,  26,  27,  28,  29,  30,  31,  32},  // NEUFUNESEPT
    { 43,  42,  41,  40,  39,  38,  37,  36,  35,  34,  33},  // HUITSIXCINQ
    { 44,  45,  46,  47,  48,  49,  50,  51,  52,  53,  54},  // MIDIXMINUIT
    { 65,  64,  63,  62,  61,  60,  59,  58,  57,  56,  55},  // ONZERHEURES
    { 66,  67,  68,  69,  70,  71,  72,  73,  74,  75,  76},  // MOINSOLEDIX
    { 87,  86,  85,  84,  83,  82,  81,  80,  79,  78,  77},  // ETRQUARTPMD
    { 88,  89,  90,  91,  92,  93,  94,  95,  96,  97,  98},  // VINGT-CINQU
    {109, 108, 107, 106, 105, 104, 103, 102, 101, 100,  99},  // ETSDEMIEPAM
};

// LED des minutes +1, +2, +3, +4 (haut-gauche, puis sens horaire).
static const uint8_t QLOCK_MINUTE_LED[4] = {111, 112, 113, 110};

// Mots : premiere LED logique = (rangee, colonne), longueur.
typedef struct { uint8_t row, col, len; } qlock_word_t;
static const qlock_word_t QLOCK_W_IL = {0, 0, 2};  // IL
static const qlock_word_t QLOCK_W_EST = {0, 3, 3};  // EST
static const qlock_word_t QLOCK_W_H_UNE = {2, 4, 3};  // UNE
static const qlock_word_t QLOCK_W_H_DEUX = {0, 7, 4};  // DEUX
static const qlock_word_t QLOCK_W_H_TROIS = {1, 6, 5};  // TROIS
static const qlock_word_t QLOCK_W_H_QUATRE = {1, 0, 6};  // QUATRE
static const qlock_word_t QLOCK_W_H_CINQ = {3, 7, 4};  // CINQ
static const qlock_word_t QLOCK_W_H_SIX = {3, 4, 3};  // SIX
static const qlock_word_t QLOCK_W_H_SEPT = {2, 7, 4};  // SEPT
static const qlock_word_t QLOCK_W_H_HUIT = {3, 0, 4};  // HUIT
static const qlock_word_t QLOCK_W_H_NEUF = {2, 0, 4};  // NEUF
static const qlock_word_t QLOCK_W_H_DIX = {4, 2, 3};  // DIX
static const qlock_word_t QLOCK_W_H_ONZE = {5, 0, 4};  // ONZE
static const qlock_word_t QLOCK_W_MIDI = {4, 0, 4};  // MIDI
static const qlock_word_t QLOCK_W_MINUIT = {4, 5, 6};  // MINUIT
static const qlock_word_t QLOCK_W_HEURE = {5, 5, 5};  // HEURE
static const qlock_word_t QLOCK_W_HEURES = {5, 5, 6};  // HEURES
static const qlock_word_t QLOCK_W_MOINS = {6, 0, 5};  // MOINS
static const qlock_word_t QLOCK_W_LE = {6, 6, 2};  // LE
static const qlock_word_t QLOCK_W_M_DIX = {6, 8, 3};  // DIX
static const qlock_word_t QLOCK_W_ET_QUART = {7, 0, 2};  // ET
static const qlock_word_t QLOCK_W_QUART = {7, 3, 5};  // QUART
static const qlock_word_t QLOCK_W_VINGT = {8, 0, 5};  // VINGT
static const qlock_word_t QLOCK_W_TIRET = {8, 5, 1};  // -
static const qlock_word_t QLOCK_W_M_CINQ = {8, 6, 4};  // CINQ
static const qlock_word_t QLOCK_W_ET_DEMIE = {9, 0, 2};  // ET
static const qlock_word_t QLOCK_W_DEMIE = {9, 3, 5};  // DEMIE
