"""Ecrit app/fuseaux.json : la regle POSIX de chaque fuseau horaire, que l'horloge ne sait pas retrouver d'apres son nom.

    uv run --no-project --with tzdata==2026.6 python site/outils/fuseaux.py
"""
import importlib.resources
import json
import pathlib

import tzdata

ROOT = pathlib.Path(__file__).resolve().parents[2]
DATA = importlib.resources.files("tzdata") / "zoneinfo"
LONGEST = 48                                                # place reservee dans les reglages (settings.hpp)


def rule(name: str) -> str:
    """Derniere ligne du fichier TZif : ce qui vaut a partir de maintenant."""
    text = DATA.joinpath(*name.split("/")).read_bytes().rstrip(b"\n").rsplit(b"\n", 1)[1].decode("ascii")
    return text.replace("/-1", "/0")                        # Groenland : l'ESP32 ne lit pas d'heure negative, on change une heure plus tard


def main() -> None:
    listed = {line.split("\t")[2].strip() for line in (DATA / "zone.tab").read_text(encoding="utf-8").splitlines() if line and line[0] != "#"}
    others = {n for n in (importlib.resources.files("tzdata") / "zones").read_text().split() if n.split("/")[0] in {z.split("/")[0] for z in listed}} - listed
    zones = {n: rule(n) for n in sorted(listed)}
    old = {n: rule(n) for n in sorted(others)}              # anciens noms, que donnent encore certains telephones
    too_long = [n for n, r in {**zones, **old}.items() if len(r) > LONGEST or not r]
    if too_long:
        raise SystemExit(f"regle vide ou trop longue : {too_long}")
    out = ROOT / "app" / "fuseaux.json"
    out.write_text(json.dumps({"zones": zones, "anciens": old}, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    print(f"{out.relative_to(ROOT).as_posix()} : {len(zones)} fuseaux et {len(old)} anciens noms, tzdata {tzdata.IANA_VERSION}, {out.stat().st_size / 1024:.0f} Ko")


if __name__ == "__main__":
    main()
