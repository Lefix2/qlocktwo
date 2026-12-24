"""Rassemble les fichiers de production dans un dossier a envoyer aux fabricants.

    python tools/export_production.py [dossier_de_sortie]

Par defaut : ~/Downloads/qlocktwo_production_<date>_rev<revision>. Le script copie ce que contient le depot,
apres avoir verifie avec maj.py que tout est a jour. La notice du dossier est docs/montage.md.
"""
import datetime as dt
import pathlib
import re
import shutil
import subprocess
import sys
import tomllib

ROOT = pathlib.Path(__file__).resolve().parents[1]
META = tomllib.loads((ROOT / "common" / "design.toml").read_text(encoding="utf-8"))["meta"]
DOSSIERS = {"pcb/main/fab": "pcb", "mech/exports/laser": "laser", "mech/exports/stl": "impression_3d", "firmware/exports": "programme"}
DEPOT = "https://github.com/Lefix2/qlocktwo/blob/main"


def notice() -> str:
    """docs/montage.md en texte simple, les liens vers le depot devenant les dossiers d'ici ou l'adresse en ligne."""
    def cible(m: re.Match) -> str:
        if "://" in m[2]:
            return f"{m[1]} ({m[2]})"
        path = (ROOT / "docs" / m[2]).resolve().relative_to(ROOT).as_posix()
        dossier = next((f"dossier {dst}" for src, dst in DOSSIERS.items() if path.startswith(src)), None)
        return dossier or f"{m[1]} ({m[2] if m[2] == 'plans_cotes.pdf' else f'{DEPOT}/{path}'})"

    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", cible, (ROOT / "docs" / "montage.md").read_text(encoding="utf-8"))
    return re.sub(r"\*\*|`", "", text)


def main(out: pathlib.Path) -> None:
    if out.exists() and any(out.iterdir()):
        sys.exit(f"{out} existe deja et n'est pas vide : choisir un autre dossier")
    if subprocess.run([sys.executable, ROOT / "tools" / "maj.py", "--verifier"]).returncode:
        sys.exit("lancer d'abord : python tools/maj.py")
    for src, dst in DOSSIERS.items():
        (out / dst).mkdir(parents=True, exist_ok=True)
        for f in sorted(p for p in (ROOT / src).iterdir() if p.is_file()):
            shutil.copy2(f, out / dst / f.name)
    shutil.copy2(ROOT / "docs" / "plans_cotes.pdf", out)
    (out / "LISEZ-MOI.txt").write_text(notice(), encoding="utf-8")
    files = sorted(p for p in out.rglob("*") if p.is_file())
    print(f"{len(files)} fichiers -> {out}")
    for f in files:
        print(f"  {f.relative_to(out)}  ({f.stat().st_size / 1024:.0f} kio)")


if __name__ == "__main__":
    default = pathlib.Path.home() / "Downloads" / f"qlocktwo_production_{dt.date.today():%Y-%m-%d}_rev{META['revision']}"
    main(pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else default)
