"""Genere les tables du programme : les langues de common/langues et l'ordre des LED de common/design.toml.

    python firmware/tools/gen_tables.py              ecrit firmware/components/core/tables.cpp
    python firmware/tools/gen_tables.py --lire en    affiche ce que la grille d'une langue allume, toutes les cinq minutes
"""
import argparse
import json
import pathlib
import re
import sys
import tomllib

ROOT = pathlib.Path(__file__).resolve().parents[2]
D = tomllib.loads((ROOT / "common" / "design.toml").read_text(encoding="utf-8"))
OUT = ROOT / "firmware" / "components" / "core" / "tables.cpp"
ROWS, COLS = D["grid"]["rows"], D["grid"]["cols"]
WORDS_MAX = 8                                           # mots d'une phrase, au plus (tables.hpp)
INTRO = 0x80                                            # marque les mots de l'introduction (« IL EST »)


def split(text: str) -> list[str]:
    """Une case par caractere ; l'apostrophe partage celle de la lettre qui la precede (O'CLOCK)."""
    return re.findall(r".['’]?", text)


def locate(grid: list[str], words: list[str], where: str) -> list[tuple[int, int]]:
    """Premiere case et longueur de chaque mot : on part du dernier, et chacun est pris au plus pres du suivant."""
    out, limit = [], len(grid)
    for word in reversed(words):
        w = split(word)
        for p in range(limit - len(w), -1, -1):
            if p % COLS + len(w) <= COLS and grid[p:p + len(w)] == w:
                break
        else:
            sys.exit(f"{where} : « {word} » introuvable dans la grille, avant la case {limit} ({' '.join(words)})")
        out.append((p, len(w)))
        limit = p
    return out[::-1]


def load(path: pathlib.Path) -> dict:
    """Une langue : ses mots, et pour chaque tranche de cinq minutes de la journee ceux qu'il faut allumer."""
    src, where = tomllib.loads(path.read_text(encoding="utf-8")), path.name
    rows = [split(r) for r in src["letters"]]
    if len(rows) != ROWS or any(len(r) != COLS for r in rows):
        sys.exit(f"{where} : la grille doit faire {ROWS} rangees de {COLS} cases")
    if len(src["phrases"]) != 12 or len(src["hours"]) != 13:
        sys.exit(f"{where} : il faut 12 phrases et 13 heures (de 0 a 12)")
    grid, words, texts, phrases = [c for r in rows for c in r], {}, [], []
    for hour in range(24):
        name = lambda h: src["hours"][h if h <= 12 else h - 12]
        for phrase in src["phrases"]:
            text = f"{src['intro']} | " + phrase.replace("{h}", name(hour)).replace("{h+1}", name((hour + 1) % 24))
            for wrong, right in src.get("exceptions", []):
                text = re.sub(rf"(?<!\S){re.escape(wrong)}(?!\S)", right, text)
            intro, rest = (part.split() for part in text.split("|"))
            found = locate(grid, intro + rest, where)
            if len(found) > WORDS_MAX:
                sys.exit(f"{where} : plus de {WORDS_MAX} mots ({text})")
            texts.append(" ".join(intro + rest))
            phrases.append([words.setdefault(w, len(words)) | (INTRO if k < len(intro) else 0) for k, w in enumerate(found)])
    # AM et PM, allumes pendant le reglage de l'heure si la grille les porte
    half = []
    for mark in (["A", "M"], ["P", "M"]):
        hits = [p for p in range(ROWS * COLS - 1) if p % COLS < COLS - 1 and grid[p:p + 2] == mark]
        half.append((hits[0], 2) if len(hits) == 1 else (0, 0))
    return {"code": path.stem, "name": src["name"], "grid": grid, "words": list(words), "phrases": phrases, "texts": texts, "half": half}


def led_order() -> list[int]:
    """LED de chaque case, dans l'ordre electrique (0 = D1), puis celle de chaque point : minute +1, +2, +3, +4."""
    leds, chain = D["leds"], D["leds"]["minutes_chain"]
    assert leds["matrix_start"] == "TL" and leds["matrix_first_row_dir"] == "LTR"
    letters = [r * COLS + (c if r % 2 == 0 else COLS - 1 - c) for r in range(ROWS) for c in range(COLS)]
    return letters + [ROWS * COLS + chain.index(corner) for corner in D["minutes"]["order"]]


def languages() -> list[dict]:
    """La langue de la facade decoupee d'abord : c'est celle du premier demarrage."""
    first = D["facade"]["language"]
    return [load(p) for p in sorted((ROOT / "common" / "langues").glob("*.toml"), key=lambda p: (p.stem != first, p.stem))]


def source(langs: list[dict]) -> str:
    c = lambda s: json.dumps(s, ensure_ascii=False)
    pair = lambda w: "{%d, %d}" % w
    order = led_order()
    out = ["// Genere par firmware/tools/gen_tables.py depuis common/langues et common/design.toml : ne pas modifier.",
           '#include "tables.hpp"', "", "namespace qlock {", "",
           f"const char REVISION[] = {c(D['meta']['revision'])};", "", "const uint8_t LED_ORDER[PIXELS] = {"]
    out += ["    " + ", ".join(f"{v:3d}" for v in order[k:k + COLS]) + "," for k in range(0, len(order), COLS)]
    out += ["};", "", "namespace {"]
    for lang in langs:
        up = lang["code"].upper()
        out += ["", f"const Word {up}_WORDS[] = {{"]
        out += [f"    {pair(w)},  // {''.join(lang['grid'][w[0]:w[0] + w[1]])}" for w in lang["words"]]
        out += ["};", f"const uint8_t {up}_PHRASES[STEPS][WORDS_MAX] = {{"]
        for k in range(0, len(lang["phrases"]), 6):
            out.append("    " + " ".join("{" + ",".join(map(str, p + [255] * (WORDS_MAX - len(p)))) + "}," for p in lang["phrases"][k:k + 6]))
        out.append("};")
    out += ["", "}  // namespace", "", "const Language LANGUAGES[] = {"]
    for lang in langs:
        up = lang["code"].upper()
        out.append(f"    {{{c(lang['code'])}, {c(lang['name'])},\n     {c(''.join(lang['grid']))},\n     {up}_WORDS, {up}_PHRASES, {pair(lang['half'][0])}, {pair(lang['half'][1])}}},")
    out += ["};", "const int LANGUAGE_COUNT = sizeof LANGUAGES / sizeof *LANGUAGES;", "", "}  // namespace qlock", ""]
    return "\n".join(out)


def show(lang: dict) -> None:
    for k, phrase in enumerate(lang["phrases"]):
        lit = {p for i in phrase for p in range(lang["words"][i & 0x7F][0], sum(lang["words"][i & 0x7F]))}
        print(f"{k // 12:02d}:{k % 12 * 5:02d}  {lang['texts'][k]}")
        for r in range(ROWS):
            print("       " + " ".join(lang["grid"][r * COLS + q][0] if r * COLS + q in lit else "·" for q in range(COLS)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lire", metavar="LANGUE")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if args.lire:
        return show(load(ROOT / "common" / "langues" / f"{args.lire}.toml"))
    langs = languages()
    OUT.write_text(source(langs), encoding="utf-8", newline="\n")
    print(f"{', '.join(lang['name'] for lang in langs)} : {len(langs[0]['phrases'])} phrases chacune -> {OUT.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()
