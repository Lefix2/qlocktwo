"""Exports de fabrication : DXF (laser), STEP (assemblage), STL (impression 3D).

Un DXF par plaque de MDF : deux en 5 mm (couronne, panneau du bloc et une equerre de L3 ;
la couronne et le panneau partagent un seul trait), deux en 3 mm (L4, fond). Un autre par
langue pour la facade, lettres comprises.

Les DXF sont en mm, y vers le haut, origine en bas a gauche du corps. Ils sont
dessines VUS DE FACE, sauf les deux plaques de 3 mm, L4 et le fond, dessinees VUES DE
L'ARRIERE : la face gravee du fond est sa face exterieure (reperes lisibles a l'endroit).

Calques : "DECOUPE" (rouge) pour tout ce qui se coupe ; "GRAVURE" (bleu) pour
les reperes du fond. Les fraisures des 16 vis ne sont pas dans les DXF : elles se font
a la main dans le panneau L1. Les avant-trous et le logement d'ecrou de L4 sont a la cote
finie : compenser le trait de laser (``--kerf`` ou reglage de la machine), la piece
``essai_vis_ecrou`` sert a la mettre au point.

Pieces imprimees (STL, en position d'impression) : cabochon de bouton (x4),
support mural.
"""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

from build123d import ExportDXF, Kind, Plane, Pos, Rot, Unit, export_step, export_stl, mirror, offset
from build123d.exporters import ColorIndex

from . import parts as parts_mod
from . import profiles
from .design import Design
from .parts import Part, assembly

# horodatage fixe : des exports identiques donnent des fichiers identiques (git)
STAMP = dt.datetime(2026, 1, 1)
_EZDXF_STAMP = re.compile(r"^\d+\.\d+(\.\d+)? @ \d{4}-\d\d-\d\dT")


def _front_view(D: Design, shape):
    """Repere horloge (y vers le bas) -> dessin vu de face, y vers le haut."""
    return Pos(0, D.size) * mirror(shape, Plane.XZ)


def _back_view(D: Design, shape):
    """Repere horloge -> dessin vu de l'arriere, y vers le haut (demi-tour dans le plan)."""
    return Pos(D.size, D.size) * Rot(0, 0, 180) * shape


def _kerf(sketch, kerf: float):
    """Compense le trait de coupe : contours agrandis, trous reduits de kerf/2."""
    if not kerf:
        return sketch
    out, count = offset(sketch, amount=kerf / 2, kind=Kind.ARC), lambda s: sum(1 + len(f.inner_wires()) for f in s.faces())
    if count(out) != count(sketch):
        raise SystemExit(f"compensation du trait : {count(sketch) - count(out)} contours perdus")
    return out


def write_dxf(D: Design, cut, path: Path, kerf: float = 0.0, engrave=(), view: str = "front") -> Path:
    """``cut`` : profil(s) a decouper ; ``engrave`` : faces a graver ; ``view`` : front | back."""
    place = _front_view if view == "front" else _back_view
    dxf = ExportDXF(unit=Unit.MM)
    dxf.add_layer("DECOUPE", color=ColorIndex.RED)
    for sk in cut if isinstance(cut, (list, tuple)) else [cut]:
        dxf.add_shape(place(D, _kerf(sk, kerf)), layer="DECOUPE")
    if engrave:
        dxf.add_layer("GRAVURE", color=ColorIndex.BLUE)
        for face in engrave:
            dxf.add_shape(place(D, face), layer="GRAVURE")
    path.parent.mkdir(parents=True, exist_ok=True)
    dxf.write(str(path))
    _freeze_dxf(path)
    return path


def _freeze_dxf(path: Path) -> None:
    """Fige les dates et identifiants que la bibliotheque DXF renouvelle a chaque ecriture :
    deux exports identiques donnent ainsi des fichiers identiques (pas de bruit dans git)."""
    jd = f"{STAMP.toordinal() + 1721424.5:.1f}"          # jour julien de STAMP
    iso = STAMP.strftime("%Y-%m-%dT%H:%M:%S+00:00")
    lines = path.read_text(encoding="utf-8").split("\n")
    for k, line in enumerate(lines[:-2]):
        key = line.strip()
        if key in ("$TDCREATE", "$TDUPDATE", "$TDUCREATE", "$TDUUPDATE"):
            lines[k + 2] = jd
        elif key in ("$FINGERPRINTGUID", "$VERSIONGUID"):
            lines[k + 2] = "{00000000-0000-0000-0000-000000000000}"
        elif _EZDXF_STAMP.match(key):                     # "1.4.5 @ 2026-12-22T00:38:15.28+00:00"
            lines[k] = key.split(" @ ")[0] + " @ " + iso
    # la section CLASSES sort dans un ordre qui change d'une execution a l'autre : on la trie
    try:
        i0 = next(k for k in range(2, len(lines)) if lines[k].strip() == "CLASSES" and lines[k - 2].strip() == "SECTION") + 1
        i1 = next(k for k in range(i0, len(lines) - 1, 2) if lines[k].strip() == "0" and lines[k + 1].strip() == "ENDSEC")
        records, cur = [], None
        for k in range(i0, i1, 2):
            if lines[k].strip() == "0" and lines[k + 1].strip() == "CLASS":
                cur = []
                records.append(cur)
            cur += lines[k:k + 2]
        lines[i0:i1] = [ln for rec in sorted(records) for ln in rec]
    except (StopIteration, TypeError):
        pass                                             # pas de section CLASSES : rien a trier
    path.write_text("\n".join(lines), encoding="utf-8", newline="")


def laser_files(D: Design, outdir: Path, kerf: float = 0.0) -> list[Path]:
    """Un DXF par plaque, numerote et nomme avec l'epaisseur de matiere ; purge les DXF perimes."""
    L, bp = D.layers, D.p.back_panel
    t4 = L["L4"].t
    test_cut, test_marks = profiles.fit_test(D)
    jobs = [
        # (nom, profils a couper, faces a graver, vue)
        (f"plaque1_L1_cadre_et_bloc_{L['L1'].t:g}mm", profiles.sheet(D, "L1"), (), "front"),
        (f"plaque2_L2_cadre_et_bloc_{L['L2'].t:g}mm", profiles.sheet(D, "L2"), (), "front"),
        (f"plaque3_L4_{t4:g}mm_vu_de_l_arriere", profiles.plate_L4(D), (), "back"),
        (f"plaque4_fond_{bp.t:g}mm_vu_de_l_arriere", profiles.back_panel(D), profiles.back_labels(D), "back"),
        ("film_diffusant_gabarit", profiles.diffuser(D), (), "front"),
        (f"essai_vis_ecrou_{t4:g}mm", test_cut, test_marks, "front"),
    ]
    out = [write_dxf(D, cut, outdir / f"{name}.dxf", kerf, engrave, view) for name, cut, engrave, view in jobs]
    out += [write_dxf(D, profiles.facade(D, code), outdir / f"facade_{code}.dxf") for code in D.languages]   # rien ne s'y emboite : jamais compensees
    for old in outdir.glob("*.dxf"):
        if old not in out:
            old.unlink()
    return out


def step_files(parts: dict[str, Part], outdir: Path) -> list[Path]:
    outdir.mkdir(parents=True, exist_ok=True)
    out = []

    def write(name, label, keep):
        path = outdir / name
        sel = {k: v for k, v in parts.items() if keep(k, v)}
        export_step(assembly(sel, label), str(path), write_pcurves=False, timestamp=STAMP)
        out.append(path)

    write("qlocktwo_assemblage.step", "QLOCKTWO", lambda k, v: True)
    write("corps_mdf.step", "corps_mdf", lambda k, v: v.group == "body" and v.meta.get("laser"))
    write("bloc_lumiere_mdf.step", "bloc_lumiere_mdf", lambda k, v: v.group == "block" and v.meta.get("laser"))
    for old in outdir.glob("*.step"):
        if old not in out:
            old.unlink()
    return out


def stl_files(D: Design, parts: dict[str, Part], outdir: Path) -> list[Path]:
    """Pieces a imprimer, dans leur position d'impression (face d'appui en z = 0) ; purge les STL perimes."""
    outdir.mkdir(parents=True, exist_ok=True)
    out = []

    def write(name, shape, tol=0.01, ang=0.1):
        path = outdir / name
        export_stl(shape, str(path), tolerance=tol, angular_tolerance=ang)
        out.append(path)

    # cabochon de bouton (x4) : collerette contre le plateau, sans supports
    write("cabochon_bouton.stl", parts_mod.cap_print(D))
    # support mural : face cote mur contre le plateau
    write("support_mural.stl", parts_mod.wall_bracket_print(D), tol=0.02, ang=0.2)
    for old in outdir.glob("*.stl"):
        if old not in out:
            old.unlink()
    return out
