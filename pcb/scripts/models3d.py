"""Modeles 3D (STEP) des pieces que ni KiCad ni EasyEDA ne fournissent.

KiCad 10 reference `ESP32-S2-MINI-1.step` et `SW_Push_1P1T_XKB_TS-1187A.step` dans
ses empreintes mais ne livre pas ces fichiers : le module et les deux poussoirs
BOOT / RESET n'apparaissaient donc pas dans la vue 3D. Ce script en genere des
volumes simples, aux cotes du constructeur, dans pcb/lib/qlocktwo.3dshapes/.

    cd mech && uv run python ../pcb/scripts/models3d.py

Repere d'un modele KiCad : origine = origine de l'empreinte, X vers la droite,
Y vers le haut de l'empreinte (y KiCad inverse), Z = hauteur au-dessus du cuivre.
"""
import datetime as dt
import pathlib

from build123d import Align, Box, Color, Compound, Cylinder, Pos, export_step

OUT = pathlib.Path(__file__).resolve().parents[1] / "lib" / "qlocktwo.3dshapes"
STAMP = dt.datetime(2026, 1, 1)          # horodatage fixe : fichiers identiques d'une execution a l'autre
LOW = (Align.CENTER, Align.CENTER, Align.MIN)

BLACK = Color(0.10, 0.10, 0.11)
METAL = Color(0.78, 0.78, 0.76)
GOLD = Color(0.83, 0.68, 0.22)
WHITE = Color(0.90, 0.90, 0.86)


def part(shape, color, label):
    shape.color = color
    shape.label = label
    return shape


def esp32_s3_mini_1():
    """ESP32-S3-MINI-1 : 15.4 x 20.5 x 2.4 mm, antenne du cote +Y de l'empreinte KiCad
    (RF_Module:ESP32-S2-MINI-1, corps de y = -9.75 a +10.25 en coordonnees KiCad)."""
    w, y0, y1 = 15.4, -10.25, 9.75                       # Y modele = -y KiCad
    pcb = Pos(0, (y0 + y1) / 2, 0) * Box(w, y1 - y0, 0.8, align=LOW)
    can_y0, can_y1 = y0 + 0.35, 4.9                      # blindage : du bord oppose a l'antenne jusqu'a la zone d'antenne
    can = Pos(0, (can_y0 + can_y1) / 2, 0.8) * Box(w - 0.8, can_y1 - can_y0, 1.6, align=LOW)
    ant = []                                             # antenne imprimee : meandre symbolique
    for k, x in enumerate((-5.6, -2.8, 0.0, 2.8, 5.6)):
        ant.append(Pos(x, 7.4, 0.8) * Box(0.5, 3.0, 0.03, align=LOW))
        if k:
            ant.append(Pos(x - 1.4, 8.9 if k % 2 else 5.9, 0.8) * Box(3.3, 0.5, 0.03, align=LOW))
    return Compound(children=[part(pcb, BLACK, "circuit"), part(can, METAL, "blindage")]
                    + [part(a, GOLD, "antenne") for a in ant], label="ESP32-S3-MINI-1")


def ts_1187a():
    """XKB TS-1187A-B-A-B : poussoir CMS 5.1 x 5.1 x 1.5 mm, pattes en (+-3.0, +-1.875)."""
    base = Box(5.1, 5.1, 0.45, align=LOW)
    cover = Pos(0, 0, 0.45) * Box(5.1, 5.1, 0.55, align=LOW)
    button = Pos(0, 0, 1.0) * Cylinder(1.6, 0.5, align=LOW)
    leads = [Pos(sx * 3.0, sy * 1.875, 0) * Box(1.0, 0.7, 0.15, align=LOW) for sx in (-1, 1) for sy in (-1, 1)]
    return Compound(children=[part(base, WHITE, "embase"), part(cover, METAL, "capot"), part(button, BLACK, "poussoir")]
                    + [part(l, METAL, "patte") for l in leads], label="TS-1187A")


MODELS = {"ESP32-S3-MINI-1": esp32_s3_mini_1, "SW_XKB_TS-1187A": ts_1187a}

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name, build in MODELS.items():
        shape = build()
        path = OUT / f"{name}.step"
        export_step(shape, str(path), write_pcurves=False, timestamp=STAMP)
        bb = shape.bounding_box()
        print(f"{path.name} : {bb.size.X:.2f} x {bb.size.Y:.2f} x {bb.size.Z:.2f} mm, {path.stat().st_size / 1024:.0f} kio")
