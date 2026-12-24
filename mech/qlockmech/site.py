"""Site de presentation : assemble site/dist/ a partir de site/src/ et du modele.

Rien n'est recopie a la main : le modele 3D, les cotes citees dans le texte et les plaques dessinees viennent de
common/design.toml et du modele, au moment de la construction. L'application (app/) est publiee avec la page, qui
emprunte a son moteur les lettres a allumer.
"""

from __future__ import annotations

import csv
import json
import re
import shutil
from pathlib import Path

import ezdxf
from ezdxf.path import make_path

from . import parts as pm
from . import profiles, web
from .design import REPO_ROOT, Design

SRC = REPO_ROOT / "site" / "src"
LASER = REPO_ROOT / "mech" / "exports" / "laser"
FAB = REPO_ROOT / "pcb" / "main" / "fab"
APP = REPO_ROOT / "app"
PDFS = {"plans_cotes.pdf": REPO_ROOT / "docs" / "plans_cotes.pdf", "schema.pdf": REPO_ROOT / "docs" / "schema" / "qlocktwo_main.pdf"}
SITE_URL = "https://lefix2.github.io/qlocktwo/"
REPO_URL = "https://github.com/Lefix2/qlocktwo"


def scene_data(D: Design) -> dict:
    """Ce que la scene 3D doit savoir du modele, en metres (repere de ``web``)."""
    c, wall = D.size / 2, D.d_panel_out - D.p.wall_bracket.t
    x, y, z = (lambda v: round((v - c) / 1000, 6)), (lambda v: round((c - v) / 1000, 6)), (lambda d: round((d - wall) / 1000, 6))
    q, lay, wb = D.panels, D.layers, D.p.wall_bracket
    block = (D.size - 2 * D.p.body.frame_w) / 2 - D.p.block.clearance
    slabs = [                                # de la facade au mur : id, arriere, avant, demi-cote, demi-cote du vide
        ("facade", D.d_facade_back, D.d_facade_back + D.p.facade.t, c, 0),
        ("film", D.d_block_front, D.d_film_front, block - D.p.facade.diffuser_margin, 0),
        ("vis", 0, 0, 0, 0), ("aimants", 0, 0, 0, 0),
        ("bloc", q["L2"].d_back, q["L1"].d_front, block, 0),
        ("carte", D.d_pcb_back, D.d_pcb_front, D.p.pcb.main.w / 2, 0),
        ("cadre", lay["L3"].d_back, lay["L1"].d_front, c, c - D.p.body.frame_w),
        ("ecrou", 0, 0, 0, 0), ("cale", lay["L4"].d_back, lay["L4"].d_front, block, 0),
        ("fond", D.d_panel_out, D.d_panel_in, c, 0),
        ("support", wall, D.d_panel_out, wb.size / 2, wb.size / 2 - wb.member_w),
    ]
    layers = [{"id": i, "back": z(b), "front": z(f), "half": h / 1000, "hole": v / 1000} if h else {"id": i} for i, b, f, h, v in slabs]
    # le support mural n'est pas centre sur l'horloge ; ses allegements commencent a `recess` de l'axe, son passage de cable en fait 2 x `notch`
    layers[-1] |= {"y": y(wb.y + wb.size / 2), "recess": x(wb.recess_x[1][0]), "notch": round(wb.conduit_w / 2000, 5)}
    return {
        "cells": [[x(px), y(py)] for px, py in D.cells + [D.minute_positions[k] for k in D.p.minutes.order]],
        "half": c / 1000, "layers": layers,
        "frontZ": z(D.d_facade_back + D.p.facade.t), "ledZ": z(D.d_pcb_front + D.p.leds.height),
    }


def sheet_svg(path: Path, title: str, full: float) -> str:
    """Plaque dessinee au trait, a partir du DXF qui part a la decoupe ; ``full`` : largeur (mm) qui remplit la colonne."""
    runs, lo, hi = [], [1e9, 1e9], [-1e9, -1e9]
    for e in ezdxf.readfile(path).modelspace():
        pts = [(v.x, v.y) for v in make_path(e).flattening(0.08)]
        runs.append(pts)
        for k in (0, 1):
            lo[k], hi[k] = min(lo[k], *(p[k] for p in pts)), max(hi[k], *(p[k] for p in pts))
    num = lambda v: f"{v:.1f}".rstrip("0").rstrip(".")
    d = "".join("M" + "L".join(f"{num(px - lo[0])} {num(hi[1] - py)}" for px, py in pts) for pts in runs)
    w, h = hi[0] - lo[0], hi[1] - lo[1]
    return f'<svg style="width:{num(100 * w / full)}%" viewBox="-1 -1 {num(w + 2)} {num(h + 2)}" role="img" aria-label="{title}"><path d="{d}"/></svg>'


def values(D: Design, built) -> dict[str, str]:
    """Valeurs citees dans le texte de la page : ``{{nom}}`` dans index.html."""
    fr = lambda v, n=2: f"{round(v, n):g}".replace(".", ",")
    lay, blk, fac, mag = D.layers, D.p.block, D.p.facade, D.p.magnets
    depth = D.d_facade_back + fac.t - D.d_panel_out
    with open(FAB / "cpl_jlc.csv", newline="", encoding="utf-8") as fh:
        placed = sum(1 for _ in csv.DictReader(fh))
    names = {code: q["nom"] for code, q in D.languages.items()}
    out = {
        "langues": f"{', '.join([*names.values()][:-1])} ou {[*names.values()][-1]}",
        "facades": ", ".join(f'<a href="{REPO_URL}/blob/main/mech/exports/laser/facade_{code}.dxf">{name}</a>' for code, name in names.items()),
        "site": SITE_URL, "depot": REPO_URL, "revision": D.p.meta.revision, "etat": D.p.meta.status,
        "taille_cm": fr(D.size / 10), "cote": fr(D.size), "epaisseur": fr(depth, 0), "epaisseur_mur": fr(depth + D.p.wall_bracket.t, 0),
        "masse": fr(pm.mass_report(built)[1] / 1000, 1), "cadre": fr(D.p.body.frame_w),
        "t5": fr(lay["L1"].t), "t3": fr(lay["L4"].t), "t_cadre": fr(sum(q.t for q in D.crowns.values())), "t_bloc": fr(sum(q.t for q in D.panels.values())), "t_film": fr(fac.diffuser_t),
        "n_led": str(len(D.led_chain)), "led": D.p.leds.type.split("-")[0], "n_lettres": str(len(D.cells)),
        "n_vis": {16: "Seize"}.get(len(blk.screws), str(len(blk.screws))), "n_aimants": {8: "huit"}.get(len(mag.positions), str(len(mag.positions))),
        "carte": fr(D.p.pcb.main.w), "n_composants": str(placed),
        "plaque": f"{fr(D.p.laser.stock[0])}\u00a0×\u00a0{fr(D.p.laser.stock[1])}",
    }
    for k in range(1, 5):
        path = next(LASER.glob(f"plaque{k}_*.dxf"))
        out[f"dessin_{k}"] = sheet_svg(path, f"Tracé de découpe de la plaque {k}", profiles.sheet_size(D))
    return out


def fill(html: str, vals: dict[str, str]) -> str:
    missing = {k for k in re.findall(r"\{\{(\w+)\}\}", html) if k not in vals}
    if missing:
        raise SystemExit(f"site/src/index.html : valeurs inconnues {sorted(missing)}")
    return re.sub(r"\{\{(\w+)\}\}", lambda m: vals[m[1]], html)


def build(D: Design, built, out: Path) -> dict:
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(SRC, out, ignore=shutil.ignore_patterns("index.html"))
    shutil.copytree(APP, out / "app")
    info = web.write_glb(D, built, out / "assets" / "horloge.glb")
    (out / "assets" / "horloge.json").write_text(json.dumps(scene_data(D), separators=(",", ":")), encoding="utf-8")
    page = fill((SRC / "index.html").read_text(encoding="utf-8"), values(D, built))
    (out / "index.html").write_text(page, encoding="utf-8", newline="\n")
    for name, path in PDFS.items():
        shutil.copy2(path, out / name)
    return info
