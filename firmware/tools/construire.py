"""Construit le programme de l'ESP32 dans l'image Docker d'Espressif et depose dans firmware/exports ce qu'il faut ecrire dans la carte.

    python firmware/tools/construire.py              construit
    python firmware/tools/construire.py --verifier   construit et compare a firmware/exports, sans y toucher
    python firmware/tools/construire.py --essai      construit la version emulee, puis lance tests/emulateur.py
    python firmware/tools/construire.py --pont       la meme, a la disposition de tests/application.py

Sous Windows, Docker peut aussi etre celui de WSL. Le travail se fait dans conteneur.sh.
"""
import argparse
import os
import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
IMAGE, CACHE = "espressif/idf:v5.5.7", "qlocktwo_build"     # le volume garde ce qui est deja compile
EXPORTS = ROOT / "firmware" / "exports"


def docker() -> tuple[list[str], bool]:
    for command, wsl in ((["docker"], False), (["wsl", "--exec", "docker"], True)):
        if shutil.which(command[0]) and subprocess.run([*command, "info"], capture_output=True).returncode == 0:
            return command, wsl
    sys.exit("construire.py : Docker ne repond pas")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--verifier", action="store_true")
    ap.add_argument("--essai", action="store_true")
    ap.add_argument("--sans-internet", action="store_true", help="avec --essai : ni heure ni meteo d'Internet")
    ap.add_argument("--pont", action="store_true")
    args = ap.parse_args()
    command, wsl = docker()
    EXPORTS.mkdir(exist_ok=True)
    place = lambda p: f"/mnt/{p.drive[0].lower()}{p.as_posix()[2:]}" if wsl else str(p)
    task = ["essayer", *(["--pont"] if args.pont else ["--sans-internet"] if args.sans_internet else [])] if args.essai or args.pont else ["comparer" if args.verifier else "construire"]
    port = ["-p", "127.0.0.1:5561:5561"] if args.pont else []
    owner = f"{os.getuid()}:{os.getgid()}" if hasattr(os, "getuid") else "0:0"
    return subprocess.run([*command, "run", "--rm", *port, "-e", f"OWNER={owner}", "-v", f"{place(ROOT)}:/projet:ro", "-v", f"{place(EXPORTS)}:/exports", "-v", f"{CACHE}:/build",
                           "--entrypoint", "bash", IMAGE, "/projet/firmware/tools/conteneur.sh", *task]).returncode


if __name__ == "__main__":
    sys.exit(main())
