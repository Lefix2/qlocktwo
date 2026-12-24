// Reglages de l'horloge. Le meme texte, une ligne « cle=valeur » par reglage, sert a la memoire et au Bluetooth.
#pragma once
#include <stddef.h>

#include "cells.hpp"
#include "light.hpp"

namespace qlock {

enum class Show : uint8_t { off, brief, always };          // animations : jamais, 20 s toutes les cinq minutes, en continu
enum class Night : uint8_t { same, calm, off };            // heures calmes : rien de special, sans animation, LED eteintes

struct Settings {
    char name[25] = "Horloge";             // nom Bluetooth
    int language = 0;
    Intro intro = Intro::always;
    uint32_t color = NEUTRAL;
    int bright = 0;                        // luminosite en % ; 0 = automatique
    int low = 4, high = 100;               // en automatique : dans le noir, en plein jour
    float day = 60;                        // lumiere au dos de l'horloge en plein jour, en lux
    Show show = Show::always;
    int level = 60;                        // force des animations, en %
    Night night = Night::calm;
    int from = 23 * 60, to = 7 * 60;       // heures calmes, en minutes depuis minuit
    float latitude = 0, longitude = 0;     // au centieme de degre ; 0, 0 = inconnue
    char place[41] = "";
    char zone[41] = "Europe/Paris";        // nom du fuseau, pour l'application
    char tz[49] = "CET-1CEST,M3.5.0,M10.5.0/3";    // sa regle, au format POSIX

    bool located() const { return latitude != 0 || longitude != 0; }
    bool calm(int minute) const;           // vrai pendant les heures calmes
};

constexpr size_t SETTINGS_TEXT = 512;      // longueur d'une valeur Bluetooth

size_t write_settings(const Settings& s, char (&out)[SETTINGS_TEXT]);
bool apply_settings(Settings& s, const char* text, size_t size);    // tout ou rien : faux si une ligne est refusee

// Ligne suivante de `text` : cle et valeur separees au premier « = ». Faux a la fin ou si la ligne est mal formee.
struct Line { char key[12]; char value[128]; };
bool next_line(const char*& text, const char* end, Line& out);

}  // namespace qlock
