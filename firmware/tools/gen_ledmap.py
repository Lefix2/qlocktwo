"""Genere la table des LED du firmware a partir de common/design.toml.

    python firmware/tools/gen_ledmap.py

Ecrit firmware/generated/ledmap.json et ledmap.h :
  - index de la LED de chaque lettre (rangee, colonne), chaine en serpentin ;
  - index des 4 LED de minutes dans l'ordre d'affichage (+1, +2, +3, +4) ;
  - position des mots de la grille francaise.
Independant du framework retenu pour le firmware.
"""
import json
import pathlib
import tomllib

ROOT = pathlib.Path(__file__).resolve().parents[2]
D = tomllib.loads((ROOT / "common" / "design.toml").read_text(encoding="utf-8"))
OUT = ROOT / "firmware" / "generated"

# Mots de la grille francaise : nom -> texte, occurrence (0 = premiere en lisant la grille).
WORDS = [
    ("IL", "IL", 0), ("EST", "EST", 0),
    ("H_UNE", "UNE", 0), ("H_DEUX", "DEUX", 0), ("H_TROIS", "TROIS", 0), ("H_QUATRE", "QUATRE", 0),
    ("H_CINQ", "CINQ", 0), ("H_SIX", "SIX", 0), ("H_SEPT", "SEPT", 0), ("H_HUIT", "HUIT", 0),
    ("H_NEUF", "NEUF", 0), ("H_DIX", "DIX", 0), ("H_ONZE", "ONZE", 0),
    ("MIDI", "MIDI", 0), ("MINUIT", "MINUIT", 0),
    ("HEURE", "HEURE", 0), ("HEURES", "HEURES", 0),
    ("MOINS", "MOINS", 0), ("LE", "LE", 0), ("M_DIX", "DIX", 1),
    ("ET_QUART", "ET", 1), ("QUART", "QUART", 0),     # (le 1er "ET" de la grille est dans QUATRE-TROIS)
    ("VINGT", "VINGT", 0), ("TIRET", "-", 0), ("M_CINQ", "CINQ", 1),
    ("ET_DEMIE", "ET", 2), ("DEMIE", "DEMIE", 0),
]


def letter_index(row: int, col: int) -> int:
    """Index electrique de la LED d'une lettre (0 = D1)."""
    g, leds = D["grid"], D["leds"]
    assert leds["matrix_start"] == "TL" and leds["matrix_first_row_dir"] == "LTR"
    return row * g["cols"] + (col if row % 2 == 0 else g["cols"] - 1 - col)


def find_words(letters):
    """Position (rangee, colonne, longueur) de chaque mot, dans l'ordre de lecture."""
    out = {}
    for name, text, occ in WORDS:
        hits = [(r, c) for r, line in enumerate(letters) for c in range(len(line)) if line.startswith(text, c)]
        assert len(hits) > occ, f"mot introuvable : {text} (occurrence {occ})"
        r, c = hits[occ]
        out[name] = {"text": text, "row": r, "col": c, "len": len(text)}
    assert out["ET_QUART"]["row"] == out["QUART"]["row"] and out["ET_DEMIE"]["row"] == out["DEMIE"]["row"]
    assert out["M_CINQ"]["row"] == out["VINGT"]["row"] and out["M_DIX"]["row"] == out["MOINS"]["row"]
    return out


def main():
    g, leds, mn = D["grid"], D["leds"], D["minutes"]
    letters = g["letters"]
    n_letters = g["rows"] * g["cols"]
    chain = leds["minutes_chain"]                       # ordre electrique apres la matrice
    minute_leds = [n_letters + chain.index(c) for c in mn["order"]]
    words = find_words(letters)
    for w in words.values():
        w["leds"] = [letter_index(w["row"], w["col"] + k) for k in range(w["len"])]
    data = {
        "led_count": n_letters + len(chain),
        "rows": g["rows"], "cols": g["cols"], "letters": letters,
        "letter_led": [[letter_index(r, c) for c in range(g["cols"])] for r in range(g["rows"])],
        "minute_leds": minute_leds,
        "words": words,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "ledmap.json").write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    h = ["// Genere par firmware/tools/gen_ledmap.py depuis common/design.toml -- ne pas modifier.",
         "#pragma once", "#include <stdint.h>", "",
         f"#define QLOCK_LED_COUNT {data['led_count']}",
         f"#define QLOCK_ROWS {g['rows']}", f"#define QLOCK_COLS {g['cols']}", "",
         "// Index de LED de chaque lettre [rangee][colonne], rangee 0 en haut, colonne 0 a gauche.",
         "static const uint8_t QLOCK_LETTER_LED[QLOCK_ROWS][QLOCK_COLS] = {"]
    for r, row in enumerate(data["letter_led"]):
        h.append("    {" + ", ".join(f"{v:3d}" for v in row) + "},  // " + letters[r])
    h += ["};", "", "// LED des minutes +1, +2, +3, +4 (haut-gauche, puis sens horaire).",
          "static const uint8_t QLOCK_MINUTE_LED[4] = {" + ", ".join(map(str, minute_leds)) + "};", "",
          "// Mots : premiere LED logique = (rangee, colonne), longueur.",
          "typedef struct { uint8_t row, col, len; } qlock_word_t;"]
    for name, w in words.items():
        h.append(f"static const qlock_word_t QLOCK_W_{name} = {{{w['row']}, {w['col']}, {w['len']}}};  // {w['text']}")
    (OUT / "ledmap.h").write_text("\n".join(h) + "\n", encoding="utf-8")
    print(f"{data['led_count']} LED, {len(words)} mots -> {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
