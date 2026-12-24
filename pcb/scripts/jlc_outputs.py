"""Sorties de fabrication JLCPCB de la carte (Gerbers, percage, BOM, CPL).

    python pcb/scripts/jlc_outputs.py           -> pcb/main/fab/

Utilise kicad-cli (KiCad 10). Ne modifie aucun fichier KiCad.

- gerbers/  + qlocktwo_<carte>_gerbers.zip : a deposer tel quel sur jlcpcb.com
- bom_jlc.csv : Comment, Designator, Footprint, LCSC Part #
- cpl_jlc.csv : Designator, Mid X, Mid Y, Layer, Rotation
Les rotations du CPL suivent la convention KiCad ; l'apercu de placement de JLCPCB
reste a controler piece par piece avant de valider la commande (broche 1).
"""
import csv
import pathlib
import shutil
import subprocess
import sys
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
KICAD_CLI = shutil.which("kicad-cli") or r"C:\Program Files\KiCad\10.0\bin\kicad-cli.exe"
BOARDS = {"main": "qlocktwo_main"}
# References LCSC par defaut pour les LED et leurs condensateurs (matrice v1.0 et LED des minutes :
# champ LCSC absent du schema).
DEFAULT_LCSC = {
    ("SKC6812RGBW-NW", "qlocktwo:LED_SKC6812RGBW_PLCC4_5.0x4.9mm_P3.2mm"): "C5348912",   # OPSCO, blanc neutre
    ("100nF", "Capacitor_SMD:C_0402_1005Metric"): "C1525",                               # 100 nF 16 V X7R 0402
}
LAYERS = "F.Cu,B.Cu,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,F.Mask,B.Mask,Edge.Cuts"


def run(*args):
    r = subprocess.run([KICAD_CLI, *map(str, args)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        sys.exit(f"kicad-cli {' '.join(map(str, args[:3]))} : echec\n{r.stdout}\n{r.stderr}")
    return r.stdout


def natural(ref):
    head = ref.rstrip("0123456789")
    return (head, int(ref[len(head):] or 0))


def main(which):
    name = BOARDS[which]
    proj = ROOT / "pcb" / which
    pcb, sch = proj / f"{name}.kicad_pcb", proj / f"{name}.kicad_sch"
    fab = proj / "fab"
    gerb = fab / "gerbers"
    if fab.exists():
        shutil.rmtree(fab)
    gerb.mkdir(parents=True)

    # ---------------------------------------------------------------- Gerbers + percage
    run("pcb", "export", "gerbers", "--output", gerb, "--layers", LAYERS, "--subtract-soldermask",
        "--no-x2", "--no-protel-ext", pcb)
    run("pcb", "export", "drill", "--output", gerb, "--format", "excellon", "--drill-origin", "absolute",
        "--excellon-units", "mm", "--excellon-separate-th", "--generate-map", "--map-format", "gerberx2", pcb)
    zpath = fab / f"{name}_gerbers.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(gerb.iterdir()):
            z.write(f, f.name)

    # ---------------------------------------------------------------- BOM
    raw = fab / "_bom_raw.csv"
    run("sch", "export", "bom", "--output", raw, "--fields", "Reference,Value,Footprint,LCSC,${DNP}",
        "--labels", "Reference,Value,Footprint,LCSC,DNP", "--exclude-dnp", sch)
    groups, missing, on_board = {}, [], set()
    with open(raw, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            for ref in [r.strip() for r in row["Reference"].split(",") if r.strip()]:
                if ref.startswith(("#", "TP")) or (ref.startswith("H") and not row["LCSC"]):
                    continue                      # trous, pastilles de test : rien a poser
                lcsc = row["LCSC"] or DEFAULT_LCSC.get((row["Value"], row["Footprint"]), "")
                if not lcsc:
                    missing.append(ref)
                    continue
                on_board.add(ref)
                groups.setdefault((lcsc, row["Value"], row["Footprint"].split(":")[-1]), []).append(ref)
    raw.unlink()
    with open(fab / "bom_jlc.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
        for (lcsc, value, fp), refs in sorted(groups.items(), key=lambda kv: natural(sorted(kv[1], key=natural)[0])):
            w.writerow([value, ",".join(sorted(refs, key=natural)), fp, lcsc])

    # ---------------------------------------------------------------- CPL
    pos = fab / "_pos_raw.csv"
    run("pcb", "export", "pos", "--output", pos, "--format", "csv", "--units", "mm", "--side", "both",
        "--use-drill-file-origin", "--exclude-dnp", pcb)
    n_cpl = {"top": 0, "bottom": 0}
    with open(pos, newline="", encoding="utf-8") as fh, open(fab / "cpl_jlc.csv", "w", newline="", encoding="utf-8") as out:
        w = csv.writer(out)
        w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        rows = sorted(csv.DictReader(fh), key=lambda r: natural(r["Ref"]))
        for r in rows:
            if r["Ref"] not in on_board:
                continue
            side = "Top" if r["Side"].lower().startswith("top") else "Bottom"
            n_cpl[side.lower()] += 1
            w.writerow([r["Ref"], f"{float(r['PosX']):.4f}mm", f"{float(r['PosY']):.4f}mm", side, f"{float(r['Rot']) % 360:g}"])
    pos.unlink()

    n_parts = sum(len(v) for v in groups.values())
    print(f"{name} : {len(list(gerb.iterdir()))} fichiers Gerber/percage -> {zpath.relative_to(ROOT)}")
    n_lcsc = len({k[0] for k in groups})
    print(f"  BOM : {len(groups)} lignes, {n_lcsc} references LCSC, {n_parts} composants a poser ({n_cpl['top']} face LED, {n_cpl['bottom']} au dos)")
    if missing:
        print("  SANS reference LCSC (non poses) :", ", ".join(sorted(missing, key=natural)))
    if n_parts != n_cpl["top"] + n_cpl["bottom"]:
        print("  ATTENTION : BOM et CPL ne listent pas le meme nombre de composants")


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "main"
    if which not in BOARDS:
        sys.exit(__doc__)
    main(which)
