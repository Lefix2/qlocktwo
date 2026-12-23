"""Documents derives de la carte : rendus 3D (docs/pcb/) et PDF du schema (docs/schema/).

    python pcb/scripts/docs_outputs.py

Utilise KiCad 10 (kicad-cli et son Python) et uv. Ne modifie aucun fichier KiCad.
"""
import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
KICAD_CLI = shutil.which("kicad-cli") or r"C:\Program Files\KiCad\10.0\bin\kicad-cli.exe"
KICAD_PY = pathlib.Path(KICAD_CLI).with_name("python.exe")
SCRIPTS = pathlib.Path(__file__).resolve().parent
MAIN = ROOT / "pcb" / "main" / "qlocktwo_main"
PCB, SCH = ROOT / "docs" / "pcb", ROOT / "docs" / "schema"
ROUTING = {"carte": "main_routage_dos.png", "usb": "main_routage_usb.png"}      # vue de main_layout.py : image

RENDERS = [
    # (image, carte, face, largeur, hauteur, options)
    ("main_face.png", MAIN, "top", 2400, 2400, []),
    ("main_dos.png", MAIN, "bottom", 2400, 2400, []),
    # quart bas-centre du dos : USB-C, interrupteur du rail LED, boutons, ESP32
    ("main_dos_controleur.png", MAIN, "bottom", 2000, 1400, ["--zoom", "2.6", "--pan", "1.4,3.9,0"]),
]


def run(*args):
    r = subprocess.run([KICAD_CLI, *map(str, args)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        sys.exit(f"kicad-cli {' '.join(map(str, args[:3]))} : echec\n{r.stdout}\n{r.stderr}")


def main():
    PCB.mkdir(parents=True, exist_ok=True)
    SCH.mkdir(parents=True, exist_ok=True)
    for name, board, side, w, h, extra in RENDERS:
        run("pcb", "render", "--output", PCB / name, "--side", side, "--width", w, "--height", h,
            "--quality", "basic", "--background", "opaque", *extra, board.with_suffix(".kicad_pcb"))
        print(f"docs/pcb/{name}")
    for board in (MAIN,):
        out = SCH / f"{board.name}.pdf"
        run("sch", "export", "pdf", "--output", out, board.with_suffix(".kicad_sch"))
        print(f"docs/schema/{out.name}")
    # routage vu a plat, ilots du plan de masse en couleurs
    dump = SCRIPTS / "build" / "board.json"
    dump.parent.mkdir(exist_ok=True)
    subprocess.run([KICAD_PY, SCRIPTS / "board_dump.py", MAIN.with_suffix(".kicad_pcb"), dump, "--fills"], check=True)
    subprocess.run(["uv", "run", "--no-project", "--with", "shapely", "--with", "matplotlib", "python", SCRIPTS / "main_layout.py", dump,
                    "render", *ROUTING, "--masse"], check=True)
    for view, name in ROUTING.items():
        shutil.copyfile(dump.with_name(f"vue_main_{view}.png"), PCB / name)
        print(f"docs/pcb/{name}")


if __name__ == "__main__":
    main()
