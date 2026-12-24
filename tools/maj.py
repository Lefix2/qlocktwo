"""Remet a jour ce qui derive des sources : decoupes, plans, rendus, fichiers JLCPCB, programme de l'ESP32, images du site.

    python tools/maj.py               refait ce qui est perime, puis controle la documentation
    python tools/maj.py --verifier    controle seulement ; sortie 1 s'il reste quelque chose a faire
    python tools/maj.py --noter       tient tout pour a jour sans rien refaire (script retouche sans effet)

Une sortie est perimee quand l'empreinte de ses sources n'est plus celle que note tools/maj.json. La
documentation et le site ne doivent citer que des fichiers qui existent, et les valeurs de common/design.toml.
"""
import argparse
import csv
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys
import threading
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parents[1]
NOTES = ROOT / "tools" / "maj.json"
KICAD = pathlib.Path(r"C:\Program Files\KiCad\10.0\bin")
PY, UV = sys.executable, ["uv", "run", "--no-project"]
MECH = ["uv", "run", "--directory", "mech", "python", "-m", "qlockmech"]
PLAN = [*UV, "--with", "shapely", "--with", "matplotlib", "python", "pcb/scripts/main_layout.py", "pcb/scripts/build/board.json"]
RAPPORT = ["--severity-error", "--exit-code-violations", "--output", "pcb/scripts/build/controle.rpt"]


def mech(*names):
    return [f"mech/qlockmech/{n}.py" for n in names]


DESIGN, LANGUES = "common/design.toml", "common/langues/*.toml"
MODELE = [DESIGN, LANGUES, "mech/assets/*.svg", *mech("design", "profiles", "parts")]
CARTE, SCHEMA, LIB = "pcb/main/*.kicad_pcb", "pcb/main/*.kicad_sch", "pcb/lib/**/*"
ROUTAGE = ["pcb/scripts/main_layout.py", "pcb/scripts/layoutlib.py", "pcb/scripts/matrice_v1.json"]
COEUR = "firmware/components/core/*"
ESP32 = [COEUR, "firmware/components/board/**/*", "firmware/main/*", "firmware/CMakeLists.txt", "firmware/partitions.csv", "firmware/sdkconfig.*",
         "firmware/tools/construire.py", "firmware/tools/conteneur.sh"]
ZIG = [*UV, "--with", "ziglang==0.17.1", "python"]

# Chaque etape : nom, sources, commandes. Les premieres servent aux suivantes.
COMMUN = [
    ("phrases et table des LED", [DESIGN, LANGUES, "firmware/tools/gen_tables.py"], [[PY, "firmware/tools/gen_tables.py"]]),
    ("moteur des pages web", [COEUR, "firmware/web/*", "firmware/tools/moteur.py"], [[*ZIG, "firmware/tools/moteur.py"]]),
]
# Puis des suites d'etapes independantes, menees de front.
MECANIQUE = [
    ("controles de la mecanique", [*MODELE, *mech("checks")], [[*MECH, "check"]]),
    ("decoupes et impression 3D", [*MODELE, *mech("export")], [[*MECH, "export"]]),
    ("rendus et plans", [*MODELE, *mech("render", "drafting", "plans")], [[*MECH, "render"]]),
    ("apercu du site", [*MODELE, *mech("web", "site"), "site/src/scene.js", "app/moteur.*", "site/src/assets/salon.*", "site/outils/captures.py"], [
        [*MECH, "site"], [*UV, "--with", "playwright", "python", "site/outils/captures.py"]]),
]
ELECTRONIQUE = [
    ("controles de la carte", [DESIGN, CARTE, SCHEMA, *ROUTAGE], [
        [KICAD / "kicad-cli.exe", "sch", "erc", *RAPPORT, "pcb/main/qlocktwo_main.kicad_sch"],
        [KICAD / "kicad-cli.exe", "pcb", "drc", *RAPPORT, "pcb/main/qlocktwo_main.kicad_pcb"],
        [KICAD / "python.exe", "pcb/scripts/board_dump.py", "pcb/main/qlocktwo_main.kicad_pcb", "pcb/scripts/build/board.json", "--fills"],
        [*PLAN, "check"], [*PLAN, "verify"]]),
    ("fichiers JLCPCB", [CARTE, SCHEMA, "pcb/scripts/jlc_outputs.py"], [[PY, "pcb/scripts/jlc_outputs.py"]]),
    ("schema et vues de la carte", [CARTE, SCHEMA, LIB, *ROUTAGE, "pcb/scripts/docs_outputs.py"], [[PY, "pcb/scripts/docs_outputs.py"]]),
]
PROGRAMME = [
    ("essais du programme", [COEUR, "firmware/tests/core_test.cpp", "firmware/tools/essais.py"], [[*ZIG, "firmware/tools/essais.py"]]),
    ("programme de l'ESP32", ESP32, [[PY, "firmware/tools/construire.py"]]),
    ("essai sur l'ESP32 emule", [*ESP32, "firmware/tests/emulateur.py"], [[PY, "firmware/tools/construire.py", "--essai"]]),
    ("essai de l'application", [*ESP32, "app/*", "firmware/tests/*"], [
        [*UV, "--with", "playwright", "--with", "websockets", "python", "firmware/tests/application.py"]]),
]
IMAGES = [
    ("fuseaux horaires", ["site/outils/fuseaux.py"], [[*UV, "--with", "tzdata==2026.6", "python", "site/outils/fuseaux.py"]]),
    ("icones de l'application", ["site/outils/icones.py"], [[*UV, "--with", "pillow", "python", "site/outils/icones.py"]]),
    ("carte du site", [CARTE, "pcb/scripts/web_textures.py"], [
        [*UV, "--with", "resvg-py", "--with", "numpy", "--with", "pillow", "python", "pcb/scripts/web_textures.py"]]),
    ("photo de la carte", [CARTE, LIB, "site/outils/photo_carte.py"], [[PY, "site/outils/photo_carte.py"]]),
]


def empreinte(sources) -> str:
    h = hashlib.sha256()
    for motif in sources:
        files = sorted((p for p in ROOT.glob(motif) if p.is_file()), key=lambda p: p.parts)      # meme ordre sous Windows et Linux
        if not files:
            sys.exit(f"tools/maj.py : aucune source ne correspond a {motif}")
        for p in files:                                    # fins de ligne ramenees a LF : meme empreinte sous Windows et Linux
            h.update(p.relative_to(ROOT).as_posix().encode() + b"\0" + p.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return h.hexdigest()[:16]


def valeurs() -> dict[str, list[str]]:
    """Passages que chaque document doit contenir, ecrits avec les valeurs de design.toml."""
    d = tomllib.loads((ROOT / DESIGN).read_text(encoding="utf-8"))
    body, blk, mag, fac, pcb, laser = d["body"], d["block"], d["magnets"], d["facade"], d["pcb"]["main"], d["laser"]["stock"]
    hang, bat, wall, ant = d["interfaces"]["hang"], d["interfaces"]["battery"], d["wall_bracket"], d["pcb"]["main"]["antenna_cutout"]
    f = lambda v: f"{round(v, 2):g}".replace(".", ",")
    t5, t3, back, block = body["layer"][0]["t"], body["plate"]["t"], d["back_panel"]["t"], sum(q["t"] for q in blk["panel"])
    n_vis, n_mag, n_let = len(blk["screws"]), len(mag["positions"]), d["grid"]["cols"] * d["grid"]["rows"]
    n_led = n_let + len(d["leds"]["minutes_chain"])
    with open(ROOT / "pcb" / "main" / "fab" / "cpl_jlc.csv", newline="", encoding="utf-8") as fh:
        n_comp = sum(1 for _ in csv.DictReader(fh))
    return {
        "README.md": [f"{f(body['size'] / 10)} × {f(body['size'] / 10)} cm", f"Révision {d['meta']['revision']} : {d['meta']['status']}"],
        "docs/montage.md": [
            f"révision {d['meta']['revision']}", f"{f(pcb['w'])} × {f(pcb['h'])} mm, {f(pcb['t'])} mm d'épaisseur", f"{n_comp} composants",
            f"4 plaques de {f(laser[0])} × {f(laser[1])} mm, 2 en MDF {f(t5)} mm et 2 en MDF {f(t3)} mm",
            f"PMMA noir de {f(fac['t'])} mm, {f(body['size'])} × {f(body['size'])} mm", f"aluminium de {f(fac['alu_t'])} mm au plus",
            f"au moins {f(pcb['t'] + fac['diffuser_t'])} mm de plus que celui de {f(t3)}",
            f"plus {f(blk['screw_len_max'] - block - t3 - back)} mm, soit {f(blk['screw_len_max'])} mm",
            f"| {n_vis} | vis à bois {f(blk['screw_d'])} × {f(blk['screw_len'])} mm", f"vis M{f(hang['screw_d'])} × {f(hang['screw_len'])}",
            f"écrou bas de {f(hang['nut_t'])} mm", f"| {n_mag} | aimants Ø{f(mag['d'])} × {f(mag['t'])} mm",
            f"| {n_mag} | pastilles d'acier Ø{f(mag['steel_d'])} × {f(mag['steel_t'])} mm", f"film diffusant de {f(fac['diffuser_t'])} mm",
            f"logement marqué {f(hang['nut_pocket_af'])}", f"avant-trou de {f(blk['screw_pilot_d'])} mm", f"les {n_vis} trous du panneau L1",
            f"Ø{f(blk['screw_sink_d'])}", f"Creuser le fond de {f(bat['fond_recess'])} mm", f"tête à {f(wall['keyhole_plate_t'] + hang['head_play'])} mm du fond",
            f"mettre les {n_vis} vis", f"{f(t3)} mm de MDF pour mordre", f"{f(-wall['keyhole_entry_dy'])} mm trop haut"],
        "mech/README.md": [
            f"KiCad = horloge + ({f(pcb['kicad_offset'][0])}, {f(pcb['kicad_offset'][1])})".replace("-", "−"), f"{f(t5)} et {f(t3)} mm", f"les {n_vis} vis",
            f"Avant-trou de {f(blk['screw_pilot_d'])} mm", f"les {n_mag} aimants"],
        "pcb/README.md": [
            f"{f(pcb['w'])} × {f(pcb['h'])} mm", f"{n_let} LED", f"D{n_let + 1} à D{n_led}", f"{f(ant[2] - ant[0])} × {round(ant[3] - ant[1])} mm"],
        "firmware/README.md": [f"{n_led} LED"],
        "app/apercu.js": [
            f"COTE = {body['size']:g}, X = [{d['grid']['x_first']:g}, {d['grid']['x_last']:g}], Y = [{d['grid']['y_first']:g}, {d['grid']['y_last']:g}], "
            f"COIN = {d['minutes']['inset']:g}, POINT = {d['minutes']['dot_d']:g}"],
    }


def documentation() -> list[str]:
    """Liens morts et valeurs perimees."""
    out = []
    listed = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "*.md"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n")
    for name in filter(None, listed):
        text = (ROOT / name).read_text(encoding="utf-8")
        out += [f"{name} : lien mort {to}" for to in re.findall(r"\]\(([^)#\s]+)", text) if "://" not in to and not (ROOT / name).parent.joinpath(to).exists()]
    ailleurs = {"schema.pdf": "docs/schema/qlocktwo_main.pdf", "plans_cotes.pdf": "docs/plans_cotes.pdf", "app/": "app", "../": "site/src"}
    for name in ("site/src/index.html", "app/index.html"):
        for to in re.findall(r'(?:href|src)="([^"#]+)"', (ROOT / name).read_text(encoding="utf-8")):
            depot = re.match(r"(?:\{\{depot\}\}|https://github\.com/Lefix2/qlocktwo)/(?:tree|blob)/main/([^{]+)$", to)
            local = depot[1] if depot else None if "{{" in to or "://" in to else ailleurs.get(to) or f"{name.rsplit('/', 1)[0]}/{to}".replace("app/../", "site/src/")
            if local and not (ROOT / local).exists():
                out.append(f"{name} : lien mort {to}")
    for name, passages in valeurs().items():
        text = " ".join((ROOT / name).read_text(encoding="utf-8").replace("\u00a0", " ").split())
        out += [f"{name} : il manque « {p} »" for p in passages if p not in text]
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--verifier", action="store_true")
    ap.add_argument("--noter", action="store_true")
    args = ap.parse_args()
    notes = json.loads(NOTES.read_text(encoding="utf-8")) if NOTES.exists() else {}
    (ROOT / "pcb" / "scripts" / "build").mkdir(exist_ok=True)
    lock, env = threading.Lock(), {**os.environ, "PYTHONIOENCODING": "utf-8"}

    def suite(etapes) -> bool:
        """Mene les etapes perimees l'une apres l'autre ; faux s'il en reste."""
        ok = True
        for name, sources, commands in etapes:
            now, start = empreinte(sources), time.time()
            if notes.get(name) == now:
                continue
            if args.verifier:
                print(f"perime : {name}")
                ok = False
                continue
            for c in [] if args.noter else commands:
                r = subprocess.run([str(x) for x in c], cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace")
                if r.returncode:
                    with lock:
                        print(f"\n{r.stdout}\n{name} : echec, la suite n'est pas faite. Corriger puis relancer.", flush=True)
                    return False
            with lock:
                notes[name] = now
                NOTES.write_text(json.dumps(dict(sorted(notes.items())), indent=1) + "\n", encoding="utf-8", newline="\n")
                print(f"{name} : a jour ({time.time() - start:.0f} s)", flush=True)
        return ok

    done = suite(COMMUN)
    if done or args.verifier:
        with ThreadPoolExecutor() as pool:
            done = all([*pool.map(suite, (MECANIQUE, ELECTRONIQUE, PROGRAMME, IMAGES)), done])
    problems = documentation()
    print("\n".join(problems) if problems else "documentation : liens et valeurs a jour")
    return 0 if done and not problems else 1


if __name__ == "__main__":
    sys.exit(main())
