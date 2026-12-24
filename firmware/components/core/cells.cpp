#include "cells.hpp"

#include <string.h>

namespace qlock {
namespace {

// Grands caracteres de 5 x 7, dessines comme sur l'originale : un octet par rangee, colonne de gauche en tete.
const uint8_t DIGITS[10][7] = {
    {0b01110, 0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b01110}, {0b00100, 0b01100, 0b00100, 0b00100, 0b00100, 0b00100, 0b01110},
    {0b01110, 0b10001, 0b00001, 0b00010, 0b00100, 0b01000, 0b11111}, {0b01110, 0b10001, 0b00001, 0b00110, 0b00001, 0b10001, 0b01110},
    {0b00010, 0b00110, 0b01010, 0b10010, 0b11111, 0b00010, 0b00010}, {0b11111, 0b10000, 0b11110, 0b00001, 0b00001, 0b10001, 0b01110},
    {0b01110, 0b10000, 0b10000, 0b11110, 0b10001, 0b10001, 0b01110}, {0b11111, 0b00001, 0b00010, 0b00010, 0b00100, 0b00100, 0b00100},
    {0b01110, 0b10001, 0b10001, 0b01110, 0b10001, 0b10001, 0b01110}, {0b01110, 0b10001, 0b10001, 0b01111, 0b00001, 0b00001, 0b01110},
};
const uint8_t CAPITALS[26][7] = {
    {0b01110, 0b10001, 0b10001, 0b11111, 0b10001, 0b10001, 0b10001}, {0b11110, 0b10001, 0b10001, 0b11110, 0b10001, 0b10001, 0b11110},
    {0b01110, 0b10001, 0b10000, 0b10000, 0b10000, 0b10001, 0b01110}, {0b11110, 0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b11110},
    {0b11111, 0b10000, 0b10000, 0b11110, 0b10000, 0b10000, 0b11111}, {0b11111, 0b10000, 0b10000, 0b11110, 0b10000, 0b10000, 0b10000},
    {0b01110, 0b10001, 0b10000, 0b10111, 0b10001, 0b10001, 0b01110}, {0b10001, 0b10001, 0b10001, 0b11111, 0b10001, 0b10001, 0b10001},
    {0b01110, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100, 0b01110}, {0b00111, 0b00010, 0b00010, 0b00010, 0b00010, 0b10010, 0b01100},
    {0b10001, 0b10010, 0b10100, 0b11000, 0b10100, 0b10010, 0b10001}, {0b10000, 0b10000, 0b10000, 0b10000, 0b10000, 0b10000, 0b11111},
    {0b10001, 0b11011, 0b10101, 0b10101, 0b10001, 0b10001, 0b10001}, {0b10001, 0b10001, 0b11001, 0b10101, 0b10011, 0b10001, 0b10001},
    {0b01110, 0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b01110}, {0b11110, 0b10001, 0b10001, 0b11110, 0b10000, 0b10000, 0b10000},
    {0b01110, 0b10001, 0b10001, 0b10001, 0b10101, 0b10010, 0b01101}, {0b11110, 0b10001, 0b10001, 0b11110, 0b10100, 0b10010, 0b10001},
    {0b01111, 0b10000, 0b10000, 0b01110, 0b00001, 0b00001, 0b11110}, {0b11111, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100},
    {0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b01110}, {0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b01010, 0b00100},
    {0b10001, 0b10001, 0b10001, 0b10101, 0b10101, 0b10101, 0b01010}, {0b10001, 0b10001, 0b01010, 0b00100, 0b01010, 0b10001, 0b10001},
    {0b10001, 0b10001, 0b10001, 0b01010, 0b00100, 0b00100, 0b00100}, {0b11111, 0b00001, 0b00010, 0b00100, 0b01000, 0b10000, 0b11111},
};
// Chiffres de 3 x 5 : trois par ligne remplissent juste les onze colonnes.
const uint8_t SMALL[10][5] = {
    {7, 5, 5, 5, 7}, {2, 6, 2, 2, 7}, {7, 1, 7, 4, 7}, {7, 1, 7, 1, 7}, {5, 5, 7, 1, 1},
    {7, 4, 7, 1, 7}, {7, 4, 7, 5, 7}, {7, 1, 1, 1, 1}, {7, 5, 7, 5, 7}, {7, 5, 7, 1, 7},
};
const uint8_t BLUETOOTH[9] = {0b00100, 0b00110, 0b10101, 0b01110, 0b00100, 0b01110, 0b10101, 0b00110, 0b00100};

void draw(Cells& out, const uint8_t* rows, int height, int width, int row, int col) {
    for (int r = 0; r < height; r++)
        for (int c = 0; c < width; c++)
            if (rows[r] >> (width - 1 - c) & 1) out.set((row + r) * COLS + col + c);
}

const uint8_t* glyph(char c) {
    if (c >= '0' && c <= '9') return DIGITS[c - '0'];
    if (c >= 'a' && c <= 'z') return CAPITALS[c - 'a'];
    if (c >= 'A' && c <= 'Z') return CAPITALS[c - 'A'];
    return nullptr;
}

}  // namespace

int find_language(const char* code) {
    for (int i = 0; i < LANGUAGE_COUNT; i++)
        if (!strcmp(LANGUAGES[i].code, code)) return i;
    return -1;
}

Cells phrase(const Language& language, int hour, int minute, Intro intro) {
    Cells out;
    const bool with_intro = intro == Intro::always || minute % 30 < 5;
    const uint8_t* words = language.phrases[(hour * 12 + minute / 5) % STEPS];
    for (int k = 0; k < WORDS_MAX && words[k] != 255; k++)
        if (with_intro || !(words[k] & 0x80)) out.set(language.words[words[k] & 0x7F]);
    return out;
}

Cells dots(int minute) {
    Cells out;
    for (int k = 0; k < minute % 5; k++) out.set(LETTERS + k);
    return out;
}

Cells big(char left, char right) {
    Cells out;
    if (const uint8_t* g = glyph(left)) draw(out, g, 7, 5, 1, 0);
    if (const uint8_t* g = glyph(right)) draw(out, g, 7, 5, 1, 6);
    return out;
}

Cells code_line(uint32_t code, int line) {
    Cells out;
    const uint32_t three = line == 0 ? code / 1000 % 1000 : code % 1000;
    draw(out, SMALL[three / 100], 5, 3, 5 * line, 0);
    draw(out, SMALL[three / 10 % 10], 5, 3, 5 * line, 4);
    draw(out, SMALL[three % 10], 5, 3, 5 * line, 8);
    return out;
}

Cells bluetooth_mark() {
    Cells out;
    draw(out, BLUETOOTH, 9, 5, 0, 3);
    return out;
}

}  // namespace qlock
