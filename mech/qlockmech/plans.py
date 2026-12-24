"""Plans cotes A3, une feuille par piece, dans un seul PDF : ``docs/plans_cotes.pdf``. Les facades des autres langues sont a la fin.

Les vues a plat viennent des memes profils que les DXF, les coupes sont prises dans les solides que
``checks`` controle ; les cotes sont mesurees sur cette geometrie (voir ``drafting``). Aucune
dimension n'est donc ecrite ici, seulement l'endroit de la feuille ou elle se pose.
"""

from __future__ import annotations

from pathlib import Path

from build123d import Circle, Plane, Pos, Rectangle
from matplotlib import rc_context

from . import parts as pm
from . import profiles
from .checks import letter_web
from .design import Design
from .drafting import COL, DIM, HIDDEN, PHANTOM, RC, SOFT, Sheet, View, fmt, save

TAB = COL + 1.0                             # tableaux et notes de la colonne de droite, 119 mm de large

# teintes : MDF du bloc, du corps, de L4 et du fond, puis les autres matieres
BLOCK, BODY, PLATE, BACK = "#f1e3cb", "#e3cda9", "#ead8b8", "#dcc199"
BOARD, FILM, ACRYLIC, STEEL, MAGNET, GLUE = "#a9d2b8", "#a8d4f0", "#4a4a4e", "#8b96a6", "#c3c8d0", "#f0c35e"
PRINT, LIGHT, SHEET = "#b9b9be", "#fbf6cf", "#e4e4e8"

# pieces d'une coupe, de la premiere dessinee a la derniere : teinte et hachures
SECTION = {
    "facade": dict(fill=ACRYLIC), "pastilles_facade": dict(fill=STEEL, w=0.18), "diffuseur": dict(fill=FILM, w=0.18),
    "L1_bloc": dict(fill=BLOCK, hatch=(45, 2.2)), "L2_bloc": dict(fill=BLOCK, hatch=(-45, 2.2)),
    "aimants": dict(fill=MAGNET), "epoxy_aimants": dict(fill=GLUE, w=0.18),
    "pcb_principal": dict(fill=BOARD), "leds": dict(fill=LIGHT),
    "L1_cadre": dict(fill=BODY, hatch=(-45, 2.2)), "L2_cadre": dict(fill=BODY, hatch=(45, 2.2)), "L3_cadre": dict(fill=BODY, hatch=(-45, 2.2)),
    "L4_corps": dict(fill=PLATE, hatch=(45, 2.2)), "fond": dict(fill=BACK, hatch=(-45, 2.2)),
    "vis_bloc": dict(fill=STEEL, z=3.0), "ecrou_de_retenue": dict(fill=GLUE, z=2.8), "vis_de_retenue": dict(fill=STEEL, z=3.0),
    "boutons": dict(fill=LIGHT), "cabochons": dict(fill=PRINT, hatch=(45, 1.6), z=2.8), "support_mural": dict(fill=PRINT, hatch=(45, 2.6)),
}


def _cut(part, plane: Plane, u0: float, u1: float, v0: float, v1: float) -> list:
    """Faces de la coupe d'une piece du modele par un plan, dans le rectangle donne de ce plan."""
    tool = plane * Pos((u0 + u1) / 2, (v0 + v1) / 2) * Rectangle(u1 - u0, v1 - v0)
    got = part.shape.intersect(tool.face())
    return [] if got is None else [f for g in (got if isinstance(got, (list, tuple)) else [got]) for f in g.faces()]


def _across(view: View, B, names, plane: Plane, *span):
    """Dessine la coupe de plusieurs pieces, chacune a sa teinte."""
    for name in names:
        faces = _cut(B[name], plane, *span)
        if faces:
            view.draw(faces, **SECTION[name])


def _at_y(y: float) -> Plane:
    """Plan de coupe horizontal : abscisse = x horloge, ordonnee = profondeur."""
    return Plane(origin=(0, 0, y), x_dir=(1, 0, 0), z_dir=(0, 0, 1))


def _at_x(x: float) -> Plane:
    """Plan de coupe vertical : abscisse = y horloge, ordonnee = profondeur."""
    return Plane(origin=(x, 0, 0), x_dir=(0, 0, 1), z_dir=(-1, 0, 0))


def _inside(S: Sheet, view: View, a: float, d0: float, d1: float, text: str, h: float = 2.2):
    """Nom d'une couche, centre sur son epaisseur."""
    x, y = view.P(a, (d0 + d1) / 2)
    S.text(x, y - h / 2, text, h, box=True)


# ------------------------------------------------------------------ 1 : ensemble
def ensemble(D: Design, B) -> Sheet:
    S = Sheet(1, "ensemble", "Ensemble et nomenclature", "1:3", "face, gauche, arrière", "voir nomenclature", "1")
    s, i, wb, f, bp, L, b, hg = (D.size, D.p.interfaces, D.p.wall_bracket, D.p.facade, D.p.back_panel, D.layers, D.p.block,
                                 D.p.interfaces.hang)
    k, y0 = 1 / 3, 268.0
    v = View(S, (26, y0), k)
    v.box(0, s, 0, s, fill=ACRYLIC, w=0.25)
    v.draw([*sum(profiles.facade_letters(D), []), *profiles.facade_dots(D)], fill="white", w=0)
    v.hdim(0, s, y0 + 8)
    v.vdim(0, s, 18)
    S.caption(26 + s * k / 2, y0 - s * k - 7, "Vue de face")

    g = View(S, (205, y0), k, u="+Y", v="-Z")                       # le mur a gauche, la facade a droite
    for name, color in (("L1_cadre", BODY), ("L2_cadre", BODY), ("L3_cadre", BODY), ("fond", BACK), ("facade", ACRYLIC)):
        bb = B[name].shape.bounding_box()
        g.box(bb.min.Y, bb.max.Y, bb.min.Z, bb.max.Z, fill=color, w=0.25)
    bb = B["support_mural"].shape.bounding_box()
    g.box(bb.min.Y, bb.max.Y, bb.min.Z, bb.max.Z, w=0.18, color=SOFT, dash=PHANTOM)
    yb = y0 - s * k
    g.hdim(D.d_panel_out, 0, yb - 8, s, "corps {}", side=1)
    g.hdim(D.d_panel_out, D.d_facade_back + f.t, yb - 15, s, "avec la façade {}", side=1)
    g.hdim(bb.min.Y, D.d_facade_back + f.t, yb - 22, (bb.max.Z, s), "du mur {}", side=1)
    S.caption(203, y0 + 6, "Vue de gauche")

    r = View(S, (242, y0), k, origin=(s, 0), u="-X")
    r.draw(profiles.back_panel(D), fill=BACK, w=0.25)
    r.draw(profiles.back_labels(D), fill="#5a4326", w=0)
    r.box(wb.x, wb.x + wb.size, wb.y, wb.y + wb.size, w=0.18, color=SOFT, dash=PHANTOM)
    hole = lambda x, y, d: (y, x - d / 2)                           # part du bord du trou, du cote de la colonne de cotes
    r.ladder([(0, 0), hole(i.als.x, i.als.y, i.als.hole_d), hole(hg.x, hg.y, hg.panel_hole_d),
              (i.usb.y, i.usb.x - i.usb.panel_slot[1] / 2), hole(i.buttons.x[-1], i.buttons.y, i.buttons.hole_d), (s, 0)], 397)
    r.hdim(wb.x, wb.x + wb.size, y0 + 8, wb.y, "support mural {}")
    r.vdim(0, wb.y, 235, (s, wb.x + wb.size))
    S.caption(242 + s * k / 2, yb - 7, "Vue de l'arrière", "en tirets : support mural")

    m, n_m, pm_ = D.p.magnets, len(D.p.magnets.positions), D.p.pcb.main
    w = s - 2 * D.p.body.frame_w - 2 * b.clearance
    rows = [("Rep.", "Nb", "Désignation", "Matière", "Plan"),
            (1, 1, f"façade {fmt(s)} × {fmt(s)}, découpée au laser", f"PMMA noir {fmt(f.t)}, ou aluminium {fmt(f.alu_t)}", "09"),
            (2, n_m, f"pastille Ø{fmt(m.steel_d)} × {fmt(m.steel_t)}, collée au dos de la façade", "acier", "09"),
            (3, 1, f"film diffusant {fmt(f.diffuser_t)}, d'une seule pièce", "film polyester ou polycarbonate", "09"),
            (4, 1, "panneau avant du bloc, L1", f"MDF {fmt(D.panels['L1'].t)}", "05"),
            (5, n_m, f"aimant Ø{fmt(m.d)} × {fmt(m.t)}", "néodyme (à confirmer)", "03, 05"),
            (6, 1, "panneau arrière du bloc, L2", f"MDF {fmt(D.panels['L2'].t)}", "06"),
            (7, 1, f"carte {fmt(pm_.w)} × {fmt(pm_.h)} × {fmt(pm_.t)}", "FR4, 2 couches", "10"),
            (8, 2, "couronne du cadre, L1 et L2", f"MDF {fmt(L['L1'].t)}", "04"),
            (9, 2, "équerre de la couronne L3", f"MDF {fmt(L['L3'].t)}", "04"),
            (10, 1, "cale de fond, L4", f"MDF {fmt(L['L4'].t)}", "07"),
            (11, 1, "fond", f"MDF {fmt(bp.t)}", "08"),
            (12, len(D.block_screws), f"vis à bois {fmt(b.screw_d)} × {fmt(b.screw_len)} à tête fraisée", "acier zingué", "03"),
            (13, 1, f"vis M{fmt(hg.screw_d)} × {fmt(hg.screw_len)} à tête cylindrique bombée, ISO 7045", "acier", "03"),
            (14, 1, f"écrou bas M{fmt(hg.screw_d)}, ISO 4035", "acier", "03"),
            (15, len(i.buttons.x), "cabochon de bouton", "impression 3D, noir", "11"),
            (16, 1, "support mural", "impression 3D", "11")]
    S.table(12, 92, (10, 10, 92, 54, 16), rows, "cclll", step=4.7)
    S.notes(202, 70, [f"Bloc et carte : {fmt(w)} × {fmt(w)} au plus,", f"logés dans le cadre et tenus par les {len(D.block_screws)} vis.",
                      f"La façade se pose à {fmt(D.d_facade_back)} mm du cadre,", "retenue par les seuls aimants.",
                      "Couches, de l'avant vers l'arrière :", "L1, L2, L3 (cadre), L4 (dans le cadre), fond."])
    return S


# --------------------------------------------------------------------- 2 : coupe
def coupe(D: Design, B) -> Sheet:
    S = Sheet(2, "coupe", "Coupe de l'empilement", "3:1 et 25:1", "coupe horizontale")
    s, f, L, Q, bp, m, pcb = D.size, D.p.facade, D.layers, D.panels, D.p.back_panel, D.p.magnets, D.p.pcb.main
    xs, ys = min(D.rim_screws, key=lambda p: (abs(p[1] - s / 2), p[0]))
    xm = min(p[0] for p in m.positions)
    x_well, y_well = D.cell(0, D.p.grid.rows // 2)
    top, jog, end = D.d_facade_back + f.t, 65.0, 101.0
    at, k = (54, 236), 3
    names = ("facade", "pastilles_facade", "diffuseur", "L1_bloc", "L2_bloc", "aimants", "epoxy_aimants", "pcb_principal", "leds",
             "L1_cadre", "L2_cadre", "L3_cadre", "L4_corps", "fond", "vis_bloc")
    low, high = D.d_panel_out - 1, top + 1
    v = View(S, at, k, v="+Y", window=(-1, jog, low, high))
    w = View(S, at, k, v="+Y", window=(jog, end, low, high))
    _across(v, B, names, _at_y(ys), -5, jog + 5, low - 1, high + 1)
    _across(w, B, names, _at_y(y_well), jog - 5, end + 5, low - 1, high + 1)
    for a in (jog, end):
        S.wave(v.P(a, 0)[0], v.P(a, D.d_panel_out - 0.8)[1], v.P(a, top + 0.8)[1])
    v.axis(a=xs, lo=D.d_panel_out - 1.5, hi=top + 1)
    v.axis(a=xm, lo=D.d_block_back - 1, hi=top + 1)
    w.axis(a=x_well, lo=D.d_panel_out - 1.5, hi=top + 1)
    w.a.add(0.0)                                                     # le bord du corps, dessine dans l'autre moitie

    y = v.P(0, top)[1]
    v.hdim(0, D.p.body.frame_w, y + 7, (top, 0))
    v.hdim(0, xs, y + 14, (top, D.d_block_front - D.head_recess), "vis {}")
    v.hdim(0, xm, y + 21, (top, D.d_magnet_front), "aimant {}")
    w.hdim(0, x_well, y + 28, top, "1re colonne de lettres {}")
    x = v.P(0, 0)[0]
    v.vdim(D.d_facade_back, top, x - 7)
    for lay in D.crowns.values():
        v.vdim(lay.d_back, lay.d_front, x - 7)
    v.vdim(D.d_panel_out, D.d_panel_in, x - 7)
    v.vdim(D.d_panel_out, 0, x - 15, text="corps {}")
    v.vdim(D.d_panel_out, top, x - 23, text="hors tout {}")
    x = w.P(end, 0)[0]
    for hi, lo in ((D.d_panel_in, D.d_panel_out), (D.d_pcb_back, D.d_panel_in), (Q["L1"].d_back, Q["L2"].d_back),
                   (Q["L1"].d_front, Q["L1"].d_back), (top, D.d_facade_back)):
        w.vdim(lo, hi, x + 8, end)
    w.vdim(D.d_block_back, D.d_block_front, x + 16, end, "bloc {}")
    w.vdim(D.d_panel_out, D.d_pcb_back, x + 16, end)
    w.vdim(D.d_pcb_back, D.d_pcb_front, x + 24, end, "carte {}")

    c = D.p.body.frame_w
    for lay in D.crowns.values():
        _inside(S, v, 1.4, lay.d_front, lay.d_back, f"couronne {lay.id}, MDF {fmt(lay.t)}", 2.0)
    _inside(S, v, c + 0.7, L["L4"].d_front, L["L4"].d_back, f"L4, MDF {fmt(L['L4'].t)}", 2.0)
    _inside(S, v, 1.4, D.d_panel_in, D.d_panel_out, f"fond, MDF {fmt(bp.t)}", 2.0)
    _inside(S, v, 31.2, Q["L2"].d_front, Q["L2"].d_back, f"panneau L2, MDF {fmt(Q['L2'].t)}")
    _inside(S, v, 55.8, Q["L1"].d_front, Q["L1"].d_back, "panneau L1", 2.0)
    _inside(S, v, 37.0, D.d_magnet_front, D.d_magnet_front - m.t, f"aimant Ø{fmt(m.d)} × {fmt(m.t)}")
    _inside(S, v, 40.0, D.d_pcb_front, D.d_pcb_back, f"carte {fmt(pcb.t)}", 2.0)
    _inside(S, v, 40.0, top, D.d_facade_back, f"façade {fmt(f.t)}")
    _inside(S, w, x_well - 5.5, -4.4, -5.4, f"puits Ø{fmt(D.p.grid.well_d)}")
    S.caption((v.P(0, 0)[0] + v.P(end, 0)[0]) / 2, v.P(0, D.d_panel_out)[1] - 9, "Coupe horizontale, vue de dessous",
              f"à gauche à y = {fmt(ys)} (vis et aimant), à droite à y = {fmt(y_well)} (axe d'une rangée de lettres)")

    # couches minces entre le bloc et la facade
    ka, y0 = 25, 104.0
    steel_x = xm + m.steel_d / 2
    xa, xb = c - 1.2, steel_x - 1.9                                  # bord du cadre, bord d'une pastille
    a = View(S, (62, y0), ka, origin=(xa, 0), v="+Y", window=(xa, xa + 2.8, -1.1, 0.75))
    e = View(S, (62 + 2.8 * ka + 7, y0), ka, origin=(xb, 0), v="+Y", window=(xb, xb + 2.8, -1.1, 0.75))
    for q, x0 in ((a, xa), (e, xb)):
        _across(q, B, ("facade", "pastilles_facade", "diffuseur", "L1_bloc", "L1_cadre"), _at_y(ys), x0 - 3, x0 + 6, -4, 3)
    glue = Pos((steel_x + xb - 3) / 2, D.d_facade_back - m.steel_glue_t / 2) * Rectangle(steel_x - xb + 3, m.steel_glue_t)
    e.draw(glue, fill=GLUE, w=0.18, z=2.5)
    for q, x0 in ((a, xa), (e, xb)):
        for edge in (x0, x0 + 2.8):
            S.wave(q.P(edge, 0)[0], q.P(0, -1.1)[1], q.P(0, 0.75)[1])
    xl, xr = a.P(xa, 0)[0], e.P(xb + 2.8, 0)[0]
    a.axis(b=0.0, lo=xa - 0.1, hi=xa + 2.8 + 0.28)
    e.axis(b=0.0, lo=xb, hi=xb + 2.9)
    e.b.add(0.0)
    a.vdim(0, D.d_facade_back, xl - 7, xa)
    a.vdim(D.d_block_front, 0, xl - 14, (c + D.p.block.clearance, xa))
    e.vdim(D.d_block_front, D.d_film_front, xr + 7, xb + 2.8, side=-1)
    e.vdim(D.d_film_front, D.d_film_front + m.steel_t, xr + 14, (xb + 2.8, steel_x))
    e.vdim(D.d_facade_back - m.steel_glue_t, D.d_facade_back, xr + 7, (steel_x, xb + 2.8), "{} de colle", side=1)
    a.hdim(c, c + D.p.block.clearance, a.P(0, -1.1)[1] - 6, (0, D.d_block_front))
    a.hdim(c + D.p.block.clearance, c + D.p.block.clearance + f.diffuser_margin, a.P(0, -1.1)[1] - 13, (D.d_block_front, D.d_film_front))
    S.text(*a.P(xa + 0.1, -0.75), "cadre", 2.2, box=True)
    S.text(*a.P(c + 0.9, -0.9), "panneau L1", 2.2, box=True)
    S.text(*a.P(xa + 0.9, 0.42), "façade", 2.2, box=True)
    S.text(*e.P(xb + 0.3, -0.04), "pastille d'acier", 2.2, box=True)
    S.text(*e.P(xb + 0.3, -0.32), "film", 2.2, box=True)
    S.text(*e.P(xb + 0.3, -0.9), "panneau L1", 2.2, box=True)
    S.caption((xl + xr) / 2, a.P(0, -1.1)[1] - 22, "Entre le bloc et la façade (25:1)",
              "à gauche au bord du cadre, à droite au bord d'une pastille ; trait d'axe : face avant du cadre, d = 0")

    rows = [("Niveau", "Profondeur d"), ("face avant de la façade", f"+{fmt(top)}"), ("dos de la façade", f"+{fmt(D.d_facade_back)}"),
            ("face avant du cadre", "0"), ("face avant du film", fmt(D.d_film_front)), ("face avant du bloc et des aimants", fmt(D.d_block_front)),
            ("face LED de la carte", fmt(D.d_pcb_front)), ("dos de la carte, avant de L4", fmt(D.d_pcb_back)),
            ("face intérieure du fond", fmt(D.d_panel_in)), ("face extérieure du fond", fmt(D.d_panel_out))]
    S.table(TAB, 128, (81, 38), rows, "lr", step=4.8)
    S.notes(TAB, 72, [f"Condition à vérifier avant de couper : le MDF de {fmt(L['L1'].t)} doit faire",
                      f"au moins {fmt(pcb.t + f.diffuser_t)} mm de plus que le MDF de {fmt(L['L4'].t)}. Sinon le film",
                      "dépasse du cadre et la façade s'en écarte."])
    return S


# ------------------------------------------------------------------- 3 : details
def details(D: Design, B) -> Sheet:
    S = Sheet(3, "fixations", "Vis du bloc, aimants, accroche murale", "6:1, 4:1, 3:1", "coupes")
    s, b, m, L, Q, hg, wb, pcb = D.size, D.p.block, D.p.magnets, D.layers, D.panels, D.p.interfaces.hang, D.p.wall_bracket, D.p.pcb.main
    xs, ys = min(D.rim_screws, key=lambda p: (abs(p[1] - s / 2), p[0]))
    # --- vis
    a0, a1 = xs - 7.5, xs + 7.0
    v = View(S, (84, 262), 6, origin=(xs, 0), v="+Y", window=(a0, a1, D.d_panel_out - 0.2, 0.1))
    _across(v, B, ("diffuseur", "L1_bloc", "L2_bloc", "pcb_principal", "L4_corps", "fond", "vis_bloc"), _at_y(ys), a0 - 3, a1 + 3, -20, 1)
    v.axis(a=xs, lo=D.d_panel_out - 0.6, hi=0.6)
    head, tip = D.d_block_front - D.head_recess, D.d_panel_in - D.tip_in_back
    xl, xr = v.P(a0, 0)[0], v.P(a1, 0)[0]
    for x in (xl, xr):
        S.wave(x, v.P(0, D.d_panel_out)[1] - 1.5, v.P(0, D.d_film_front)[1] + 1.5)
    v.vdim(tip, head, xl - 7, xs, "longueur {}, tête comprise")
    v.vdim(head, D.d_block_front, xr + 7, (xs + b.screw_head_d / 2, a1), side=1)
    v.vdim(D.d_block_front - (b.screw_sink_d - b.screw_clear_d) / 2, D.d_block_front, xr + 14, (xs + b.screw_clear_d / 2, a1), side=1)
    v.vdim(tip, D.d_panel_in, xr + 7, (xs, a1), side=1)
    v.vdim(D.d_panel_out, tip, xr + 7, (a1, xs), side=-1)
    top = v.P(0, D.d_block_front)[1]
    v.hdim(xs - b.screw_head_d / 2, xs + b.screw_head_d / 2, top + 9, head, "tête Ø{}")
    v.hdim(xs - b.screw_sink_d / 2, xs + b.screw_sink_d / 2, top + 16, D.d_block_front, "fraisure Ø{}, 90°, à la main")
    r = b.screw_clear_d / 2
    v.hdim(xs - r, xs + r, v.P(0, Q["L2"].d_front + 1.2)[1], Q["L1"].d_back, "Ø{}", side=1)
    v.hdim(xs - r, xs + r, v.P(0, Q["L2"].d_back + 1.2)[1], Q["L2"].d_back, "Ø{}", side=1)
    v.hdim(xs - pcb.screw_hole_d / 2, xs + pcb.screw_hole_d / 2, v.P(0, (D.d_pcb_front + D.d_pcb_back) / 2)[1] - 1, D.d_pcb_back, "Ø{}", side=1)
    r = b.screw_pilot_d / 2
    v.hdim(xs - r, xs + r, v.P(0, D.d_panel_in + 0.9)[1], D.d_panel_in, "Ø{}", side=1)
    for d0, d1, t in ((Q["L1"].d_front, Q["L1"].d_back, "L1"), (Q["L2"].d_front, Q["L2"].d_back, "L2"), (D.d_pcb_front, D.d_pcb_back, "carte"),
                      (L["L4"].d_front, L["L4"].d_back, "L4"), (tip, D.d_panel_out, "fond")):
        _inside(S, v, a0 + 0.5, d0, d1, t)
    S.caption((xl + xr) / 2, v.P(0, D.d_panel_out)[1] - 9, f"Vis à bois, {len(D.block_screws)} × (6:1)", "trous au laser ; rien dans le fond")

    # --- accroche murale : debout, le mur a droite
    b0, b1, d0, d1 = wb.y - 3, wb.y + wb.member_w + 5, D.d_pcb_front + 1.5, D.d_panel_out - wb.t
    h = View(S, (196, 272), 3, origin=(d0, b0), u="-Y", v="-Z", window=(d0, d1 - 1, b0, b1))
    _across(h, B, ("pcb_principal", "L4_corps", "fond", "support_mural", "ecrou_de_retenue", "vis_de_retenue"), _at_x(hg.x), b0 - 3, b1 + 3, -40, 0)
    h.axis(b=hg.y, lo=d0 + 1, hi=d1 - 2)
    k = D.hang
    z = lambda t: D.d_pcb_back - t                                  # hauteur au dos de la carte -> profondeur
    yt, yl = h.P(0, b0)[1], h.P(0, b1)[1]
    h.hdim(D.d_panel_out, z(D.panel_out_height + wb.keyhole_plate_t), yt + 4, wb.y)
    h.hdim(d1, D.d_panel_out, yt + 11, wb.y, "support {}")
    h.hdim(z(k.z_head), z(k.z_tip), yl - 6, hg.y + hg.screw_d / 2, "vis M" + fmt(hg.screw_d) + " × {}")
    h.hdim(z(k.nut_z1), z(k.nut_z0), yl - 13, hg.y + hg.nut_af / 2, "écrou {}", side=-1)
    h.hdim(z(k.z_head), z(D.panel_out_height + wb.keyhole_plate_t), yl - 13, hg.y + hg.head_d / 2, "jeu {}", side=1)
    x = h.P(d1, 0)[0]
    h.vdim(hg.y - hg.head_d / 2, hg.y + hg.head_d / 2, x + 8, z(k.z_head + hg.head_h), "Ø{}")
    h.vdim(hg.y, wb.y, x + 16, (z(k.z_head + hg.head_h), d1))
    x = h.P(d0, 0)[0]
    h.vdim(hg.y - hg.nut_pocket_af / 2, hg.y + hg.nut_pocket_af / 2, x - 6, D.d_pcb_back, "{} sur plats")
    for da, db, t in ((D.d_pcb_front, D.d_pcb_back, "carte"), (D.d_pcb_back, D.d_panel_in, "L4"), (D.d_panel_in, D.d_panel_out, "fond")):
        S.text(h.P((da + db) / 2, 0)[0] + 1.0, h.P(0, b1 - 3.5)[1], t, 2.0, ha="center", rot=90, box=True)
    S.text(*h.P(D.d_panel_out - 7.4, wb.y + 1.6), "support mural", 2.2, box=True)
    x = h.P(d1, 0)[0]
    S.rect(x, h.P(0, b1)[1], x + 1.2, h.P(0, b0)[1], w=0, fill=SOFT)
    S.text(x + 2.5, h.P(0, b1)[1] + 1, "mur", 2.2)
    S.caption((h.P(d0, 0)[0] + h.P(d1, 0)[0]) / 2, yl - 23, "Accroche murale (3:1)", "coupe verticale dans l'axe de l'horloge")

    # --- aimant du haut, au milieu : aucune vis dans son plan
    xm, ym = min(m.positions, key=lambda p: (p[1], abs(p[0] - s / 2)))
    a0, a1, top = xm - 18.5, xm + 18.5, D.d_facade_back + D.p.facade.t
    q = View(S, (120, 84), 4, origin=(xm, 0), v="+Y", window=(a0, a1, D.d_pcb_front, top + 0.2))
    _across(q, B, ("facade", "pastilles_facade", "diffuseur", "L1_bloc", "L2_bloc", "aimants", "epoxy_aimants", "pcb_principal"),
            _at_y(ym), a0 - 5, a1 + 5, -14, 5)
    xl, xr = q.P(a0, 0)[0], q.P(a1, 0)[0]
    for x in (xl, xr):
        S.wave(x, q.P(0, D.d_block_back)[1] - 1, q.P(0, top)[1] + 1.5)
    q.axis(a=xm, lo=D.d_block_back - 0.5, hi=top + 1)
    yt = q.P(0, top)[1]
    q.hdim(xm - m.steel_d / 2, xm + m.steel_d / 2, yt + 6, D.d_film_front, "pastille Ø{}")
    yl = q.P(0, D.d_block_back)[1]
    q.hdim(xm - m.d / 2, xm + m.d / 2, yl - 6, D.d_magnet_front - m.t, "aimant Ø{}")
    q.hdim(xm - m.hole_d / 2, xm + m.hole_d / 2, yl - 13, Q["L1"].d_back, "trou de L1 Ø{}")
    q.vdim(D.d_magnet_front - m.t, D.d_magnet_front, xr + 7, xm + m.d / 2)
    q.vdim(Q["L1"].d_back, D.d_magnet_front - m.t, xr + 7, xm + m.hole_d / 2, "{} d'époxy", side=-1)
    q.vdim(Q["L1"].d_back, Q["L1"].d_front, xl - 7, a0)
    q.vdim(Q["L2"].d_back, Q["L2"].d_front, xl - 7, a0)
    _inside(S, q, a0 + 0.6, Q["L1"].d_front, Q["L1"].d_back, "L1")
    _inside(S, q, a0 + 0.6, Q["L2"].d_front, Q["L2"].d_back, "L2")
    _inside(S, q, a0 + 0.6, top, D.d_facade_back, "façade")
    S.caption((xl + xr) / 2, yl - 23, f"Aimant, {len(m.positions)} × (4:1)", f"film entier de {fmt(D.p.facade.diffuser_t)} devant ; pastille collée à la façade")

    y = S.notes(214, 104, [f"{fmt(b.screw_d)} × {fmt(b.screw_len)} : longueur réelle de {fmt(b.screw_len_max)} mm au plus.",
                           f"Une vis vendue pour {fmt(b.screw_len)} peut faire {fmt(b.screw_len + 1.5)} :",
                           "sa pointe sortirait derrière l'horloge.", "Serrer à la main, jamais sans la carte."], title="Vis du bloc")
    S.notes(214, y - 3, ["Elle porte seule l'horloge.", "L'écrou s'appuie sur le fond ;", "la colle ne fait que le tenir."], title=f"Vis M{fmt(hg.screw_d)}")
    return S


# --------------------------------------------------------------------- 4 : cadre
def cadre(D: Design, B) -> Sheet:
    S = Sheet(4, "cadre", "Cadre : couronnes L1, L2 et équerres L3", "1:4, 1:5, 2:1", "face", f"MDF {fmt(D.layers['L1'].t)}", "2 couronnes, 2 équerres")
    s, w, r = D.size, D.p.body.frame_w, D.p.block.corner_r
    k, y0 = 1 / 4, 262.0
    v = View(S, (34, y0), k)
    v.draw(profiles.frame(D), fill=BODY)
    y1 = y0 - s * k
    v.hdim(0, s, y0 + 7)
    v.vdim(0, s, 27)
    v.hdim(w, s - w, y1 - 7, s - w - r)
    v.hdim(0, w, y1 - 14, (s, s - w - r), side=1)
    v.vdim(w, s - w, 34 + s * k + 7, s - w - r)
    v.radius(w + r, w + r, r, v.P(90, 90), "4 × R{}")
    S.caption(34 + s * k / 2, y1 - 23, "Couronnes L1 et L2", "2 pièces identiques, aucun perçage")

    x0 = 180.0
    h = View(S, (x0, y0), k)
    first, second = profiles.frame_halves(D)
    h.draw(first, fill=BODY)
    h.draw(second, w=0.18, color=SOFT, dash=PHANTOM, z=1.5)
    j, q, c = profiles.half_joint(D), D.p.body.dovetail, w / 2
    h.hdim(0, j, y0 + 7)
    h.vdim(0, s, x0 - 7)
    h.hdim(0, s - j, y1 - 7, s, side=1)
    h.radius(w + r, w + r, r, h.P(90, 90), "2 × R{}")
    S.caption(x0 + s * k / 2, y1 - 23, "Équerre L3", "2 pièces identiques, la seconde tournée d'un demi-tour (tirets)")

    kd, win = 2, (j - 13, s + 2, -2, w + r + 4)                     # l'angle haut droit de la couronne L3
    d = View(S, (359, 222), kd, origin=((win[0] + win[1]) / 2, (win[2] + win[3]) / 2), window=win)
    d.draw(second, fill=PLATE)
    d.draw(first, fill=BODY)
    (xl, yt), (xr, yb) = d.P(win[0], win[2]), d.P(win[1], win[3])
    S.wave(xl, d.P(0, w)[1] - 1, d.P(0, 0)[1] + 1)
    d.hdim(j, s, yt + 5)
    d.hdim(j, j + q.depth, yb - 5, c + q.head / 2)
    d.vdim(0, w, xl - 13, win[0])
    d.vdim(c - q.neck / 2, c + q.neck / 2, xl - 6, j)
    d.vdim(c - q.head / 2, c + q.head / 2, xr + 6, j + q.depth)
    d.radius(j, w + r, r, d.P(j - 5, w + r + 1), "R{}")
    S.caption((xl + xr) / 2, yb - 19, "Queue d'aronde, à chaque raccord (2:1)", f"logement plus grand de {fmt(q.play)} de chaque côté et au bout")

    ks, xs, ys = 1 / 5, 50.0, 110.0
    n = View(S, (xs, ys), ks)
    n.draw(profiles.frame(D), fill=BODY)
    n.draw(profiles.panel_L1(D, shared_contour=True), fill=BLOCK, w=0.25)
    n.draw(profiles.half_on_sheet(D), fill=PLATE)
    full = profiles.sheet_size(D)
    n.hdim(0, full, ys - s * ks - 6, (s, j - full + s))
    n.vdim(s - full, s, xs - 6, (full - s, 0))
    x = xs + full * ks + 8
    S.text(x, ys, "Plaques 1 et 2 à la découpe (1:5)", 3.0, bold=True)
    S.notes(x, ys - 7, [
        "Dans chacune : une couronne, le panneau du bloc et une équerre de L3.",
        "Un seul trait sépare la couronne du panneau : c'est lui qui fait leur jeu",
        "(0,15 à 0,2 mm par côté). L'équerre se découpe à part.",
        "Couper de l'intérieur vers l'extérieur.", "",
        "Assemblage : coller la plaque 1 sur la plaque 2, panneaux encore emboîtés.",
        "Emboîter les deux équerres à plat, puis les coller derrière la couronne L2,",
        "bords extérieurs alignés, raccords sur les chants haut et bas.",
    ])
    return S


# ------------------------------------------------------- 5 et 6 : panneaux du bloc
def _panel(D: Design, which: str, number: int, name: str, title: str):
    """Partie commune aux deux panneaux : contour, puits, trous des vis. Renvoie la feuille, la vue, les
    lignes du tableau des trous et la fonction qui pose un repere."""
    S = Sheet(number, name, title, "1:2", "face", f"MDF {fmt(D.panels[which].t)}", "1")
    b, g, s = D.p.block, D.p.grid, D.size
    x0, y0 = 38.0, 268.0
    v = View(S, (x0, y0), 0.5)
    v.draw({"L1": profiles.panel_L1, "L2": profiles.panel_L2}[which](D, shared_contour=True), fill=BLOCK)
    e0, _, e1, _ = D.frame_rect
    c = s / 2
    v.axis(a=c, lo=e0 - 4, hi=e1 + 4)
    v.axis(b=c, lo=e0 - 4, hi=e1 + 4)
    xs = sorted({p[0] for p in D.block_screws})                     # 27.5 47.5 154.5 225 295.5 402.5 422.5
    ys = sorted({p[1] for p in D.block_screws})
    top, bot, left, right = v.P(0, e0)[1], v.P(0, e1)[1], v.P(e0, 0)[0], v.P(e1, 0)[0]
    pitch = lambda n, p: f"{n} × {fmt(p)} = {{}}"
    v.hdim(xs[2], xs[4], top + 6, ys[2], "vis {}")
    v.hdim(g.x_first, g.x_last, top + 12.5, g.y_first, pitch(g.cols - 1, D.pitch_x))
    v.hdim(xs[1], xs[5], top + 19, ys[0], "vis {}")
    v.vdim(ys[2], ys[4], left - 6, xs[2], "vis {}")
    v.vdim(g.y_first, g.y_last, left - 12.5, g.x_first, pitch(g.rows - 1, D.pitch_y))
    v.vdim(ys[1], ys[5], left - 19, xs[0], "vis {}")
    v.hdim(xs[0], xs[6], bot - 13, ys[5], "vis {}")
    v.vdim(ys[0], ys[6], right + 13, xs[5], "vis {}")
    q = D.minute_positions
    v.hdim(q["BL"][0], q["BR"][0], bot - 19.5, q["BL"][1], "minutes {}")
    v.vdim(q["TR"][1], q["BR"][1], right + 19.5, q["TR"][0], "minutes {}")
    v.hdim(e0, e1, bot - 26, e1 - b.corner_r, "contour {}")
    v.vdim(e0, e1, right + 26, e1 - b.corner_r, "contour {}")
    v.radius(e1 - b.corner_r, e0 + b.corner_r, b.corner_r, v.P(e1 + 4, e0 - 14), "4 × R{}")

    def mark(letter, x, y, r, to):
        X, Y = v.P(*to)
        v.leader(x, y, (X, Y), r=r)
        S.bubble(X + (5 if to[0] >= x else -5), Y, letter)

    mark("A", *D.cell(7, 0), g.well_d / 2, (D.col_x(7) + 14, 58))
    mark("B", *q["TL"], D.p.minutes.well_d / 2, (4, 6))
    mark("C", xs[3], ys[0], b.screw_clear_d / 2, (xs[3] + 26, 40))
    sink = f"passage des vis ; fraisure 90°, Ø{fmt(b.screw_sink_d)}, à la main" if which == "L1" else "passage des vis"
    rows = [("", "Nb", "Trou", "Rôle"), ("A", v.count(g.well_d), f"Ø{fmt(g.well_d)}", "puits des lettres"),
            ("B", v.count(D.p.minutes.well_d), f"Ø{fmt(D.p.minutes.well_d)}", "puits des minutes"),
            ("C", v.count(b.screw_clear_d), f"Ø{fmt(b.screw_clear_d)}", sink)]
    return S, v, rows, mark


SYMMETRY = ["Tous les trous sont symétriques par rapport aux deux axes", "du panneau, qui sont aussi ceux de l'horloge."]


def panneau_l1(D: Design, B) -> Sheet:
    S, v, rows, mark = _panel(D, "L1", 5, "panneau_L1", "Panneau avant du bloc, L1")
    m, b = D.p.magnets, D.p.block
    xs, ys = sorted({p[0] for p in m.positions}), sorted({p[1] for p in m.positions})
    bot, right = v.P(0, D.frame_rect[3])[1], v.P(D.frame_rect[2], 0)[0]
    v.hdim(xs[0], xs[2], bot - 6.5, ys[2], "aimants {}")
    v.vdim(ys[0], ys[2], right + 6.5, xs[2], "aimants {}")
    mark("D", xs[1], ys[0], m.hole_d / 2, (xs[1] - 30, 58))
    rows.append(("D", v.count(m.hole_d), f"Ø{fmt(m.hole_d)}", f"aimants Ø{fmt(m.d)} × {fmt(m.t)}"))
    y = S.table(TAB, 285, (8, 11, 17, 83), rows, "ccll", step=5.0)
    depth = (b.screw_sink_d - b.screw_clear_d) / 2
    S.notes(TAB, y - 8, [
        *SYMMETRY, "",
        f"Contour {fmt(D.frame_rect[2] - D.frame_rect[0])} : trait commun avec la couronne L1 (plan 04).", "Le trait du laser fait le jeu dans le cadre.", "",
        f"Fraisures : {fmt(depth)} mm de profondeur côté avant, faites à la main,", f"jusqu'à ce que la tête arrive {fmt(D.head_recess)} mm sous la surface.",
        "Elles ne sont pas dans le DXF.", "",
        f"Aimants : au ras de la face avant, {fmt(D.magnet_glue_t)} mm d'époxy au fond.", "Le panneau L2 fait le fond des trous."], title="Notes")
    return S


def panneau_l2(D: Design, B) -> Sheet:
    S, v, rows, mark = _panel(D, "L2", 6, "panneau_L2", "Panneau arrière du bloc, L2")
    u, s = D.p.interfaces.usb, D.size
    legs = [p for p, _ in D.usb_through_pads()[:len(D.USB_LEGS)]]
    rows.append(("D", v.count(u.leg_relief_d), f"Ø{fmt(u.leg_relief_d)}", "place des soudures de la prise USB-C (détail)"))
    y = S.table(TAB, 285, (8, 11, 17, 83), rows, "ccll", step=5.0)
    S.notes(TAB, y - 8, [SYMMETRY[0], "du panneau, sauf D, qui l'est de l'axe vertical.", "",
                         f"Contour {fmt(D.frame_rect[2] - D.frame_rect[0])} : trait commun avec la couronne L2 (plan 04).", "",
                         "Pas de trou en face des aimants : L2 en fait le fond."], title="Notes")
    # detail des 4 trous de la prise USB-C, sur la cloison entre deux puits
    k, xc, yc = 3, 350.0, 128.0
    win = (u.x - 15, u.x + 15, u.y - 9.5, u.y + 9.5)
    d = View(S, (xc, yc), k, origin=(u.x, u.y), window=win)
    d.draw(profiles.panel_L2(D, shared_contour=True), fill=BLOCK)
    d.axis(a=u.x, lo=win[2] - 1, hi=win[3] + 1)
    d.axis(b=u.y, lo=win[0] - 1, hi=win[1] + 1)
    xx, yy = sorted({round(p[0], 6) for p in legs}), sorted({round(p[1], 6) for p in legs})
    d.hdim(xx[0], xx[1], d.P(0, win[2])[1] + 5, yy[0])
    d.vdim(yy[0], yy[1], d.P(win[1], 0)[0] + 5, xx[1])
    X, Y = d.P(xx[0] - 6.5, yy[0])
    d.leader(xx[0], yy[0], (X, Y), r=u.leg_relief_d / 2)
    S.bubble(X - 5, Y, "D")
    S.text(d.P(win[0], 0)[0], d.P(0, win[3])[1] - 7, f"axe des 4 trous à {fmt(u.y - s / 2)} mm sous l'axe horizontal", 2.2, color=DIM)
    S.caption(xc, d.P(0, win[3])[1] - 14, "Détail D (3:1)", "entre les puits des rangées 7 et 8, sur l'axe vertical")
    return S


# ------------------------------------------------------------- 7 : cale de fond L4
def cale_l4(D: Design, B) -> Sheet:
    S = Sheet(7, "cale_L4", "Cale de fond, L4", "1:2, détail 3:1", "face", f"MDF {fmt(D.layers['L4'].t)}", "1")
    s, b, h = D.size, D.p.block, D.p.interfaces.hang
    x0, y0 = 38.0, 268.0
    v = View(S, (x0, y0), 0.5)
    v.draw(profiles.plate_L4(D), fill=PLATE)
    v.box(0, s, 0, s, w=0.18, color=SOFT, dash=PHANTOM, z=1.0)
    for n, (_, box) in enumerate(D.pockets, 1):
        v.box(box[0], box[2], box[1], box[3], w=0.1, color=SOFT, z=2.4)
        X, Y = v.P((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
        if box[2] - box[0] < 8:                                     # trop etroit : le numero se met a cote
            X -= 4.5
        if any(o is not box and o[0] < box[2] < o[2] and o[1] < box[3] and box[1] < o[3] for _, o in D.pockets):
            X = v.P((box[0] * 0.62 + box[2] * 0.38), 0)[0]          # il mord sur son voisin de droite
        S.text(X, Y - 1.1, str(n), 2.2, ha="center", color=DIM, bold=True)
    e0, e1 = D.block_rect[0], D.block_rect[2]
    top, bot, left, right = y0, y0 - s / 2, x0, x0 + s / 2
    xs, ys = sorted({p[0] for p in D.block_screws}), sorted({p[1] for p in D.block_screws})
    v.hdim(xs[2], xs[4], top + 5, ys[2], "vis {}")
    v.hdim(xs[1], xs[5], top + 11.5, ys[0], "vis {}")
    v.hdim(xs[0], xs[6], bot - 5.5, ys[5], "vis {}")
    v.hdim(e0, e1, bot - 12, e1 - 10, "contour {}")
    v.vdim(ys[2], ys[4], left - 5, xs[2], "vis {}")
    v.vdim(ys[1], ys[5], left - 11.5, xs[0], "vis {}")
    v.vdim(ys[0], ys[6], right + 6, xs[5], "vis {}")
    v.vdim(e0, e1, right + 12.5, e1 - 10, "contour {}")
    v.dia(xs[3], ys[0], b.screw_pilot_d, v.P(xs[3] + 34, 46), "avant-trous des vis")
    v.radius(e1 - (b.corner_r - b.clearance), e0 + b.corner_r - b.clearance, b.corner_r - b.clearance, v.P(e1 - 34, 44), "4 × R{}")
    v.leader(h.x + h.nut_pocket_af / 2, h.y, v.P(h.x + 34, h.y - 26), f"écrou M{fmt(h.screw_d)} (détail)")
    v.leader(0, 0, (x0 - 5, y0 + 5), "0")

    rows = [("N°", "Contenu", "x", "y", "largeur", "hauteur")]
    names = {"donnees LED (U5, C213)": "données LED (U5, C213)", "capteur de lumiere": "capteur de lumière", "horloge temps reel": "horloge temps réel",
             "regulateur 3V3": "régulateur 3,3 V", "bouton soleil": "bouton luminosité", "USB-C, alimentation, BOOT/RESET": "USB-C, alim., BOOT, RESET"}
    for n, (name, q) in enumerate(D.pockets, 1):
        rows.append((n, names.get(name, name), fmt(q[0]), fmt(q[1]), fmt(q[2] - q[0]), fmt(q[3] - q[1])))
    y = S.table(TAB, 285, (8, 46, 16, 16, 16, 17), rows, "clrrrr", step=4.6)
    S.notes(TAB, y - 5.5, [
        "x, y : coin haut gauche de chaque évidement, mesuré depuis", "le coin haut gauche du cadre (repère 0), vu de face.",
        f"Bord de la plaque à {fmt(e0)} mm de ce repère. Angles R{fmt(D.p.cavities.corner_r)}.",
        "Le DXF est dessiné vu de l'arrière : c'est le miroir de ce plan."])
    # logement de l'ecrou
    k, xc, yc = 3, 322.0, 98.0
    d = View(S, (xc, yc), k, origin=(h.x, h.y), window=(h.x - 9, h.x + 9, h.y - 8.5, h.y + 8.5))
    d.draw(profiles.plate_L4(D), fill=PLATE)
    d.axis(a=h.x, lo=h.y - 9, hi=h.y + 9)
    d.axis(b=h.y, lo=h.x - 10, hi=h.x + 10)
    d.vdim(h.y - h.nut_pocket_af / 2, h.y + h.nut_pocket_af / 2, xc + 33, h.x, "{} sur plats")
    S.notes(xc + 39, yc + 13, [f"Axe à {fmt(h.y)} mm du haut", "du cadre, sur l'axe vertical.", "", "Cote finie : régler le trait",
                               "avec la pièce d'essai, pour", "que l'écrou entre en force."], 2.1, 3.8)
    S.caption(xc, yc - 33, f"Logement de l'écrou M{fmt(h.screw_d)} (3:1)")
    return S


# --------------------------------------------------------------------- 8 : fond
def fond(D: Design, B) -> Sheet:
    S = Sheet(8, "fond", "Fond", "1:2, détail 1:1", "arrière (face gravée)", f"MDF {fmt(D.p.back_panel.t)}", "1")
    s, i, bat = D.size, D.p.interfaces, D.p.interfaces.battery
    x0, y0 = 34.0, 272.0
    v = View(S, (x0, y0), 0.5, origin=(s, 0), u="-X")
    v.draw(profiles.back_panel(D), fill=BACK)
    v.draw(profiles.back_labels(D), fill="#4a3518", w=0)
    v.draw(profiles.battery_recess(D), w=0.25, dash=HIDDEN)
    v.axis(a=s / 2, lo=-8, hi=s + 8)
    y1 = y0 - s / 2
    v.hdim(0, s, y1 - 13)
    v.vdim(0, s, x0 - 8, s)
    right = x0 + s / 2
    q = D.battery_pocket
    v.ladder([(0, 0), (i.als.y, i.als.x - i.als.hole_d / 2), (i.hang.y, i.hang.x - i.hang.panel_hole_d / 2), (i.usb.y, i.usb.x - i.usb.panel_slot[1] / 2),
              (i.service.reset[1], min(i.service.boot[0], i.service.reset[0]) - i.service.hole_d / 2),
              (i.buttons.y, min(i.buttons.x) - i.buttons.hole_d / 2), (s, 0)], right + 6)
    v.dia(i.als.x, i.als.y, i.als.hole_d, v.P(290, 70), "capteur de lumière")
    v.dia(i.hang.x, i.hang.y, i.hang.panel_hole_d, v.P(290, 160), f"vis M{fmt(i.hang.screw_d)} de l'accroche murale")
    v.leader(q[0], q[1] + 4, v.P(q[0] - 14, 318), "creux intérieur (pile),", f"{fmt(bat.fond_recess)} de profondeur")
    yq = v.P(0, 415)[1]
    v.hdim(q[0], q[2], yq, q[3] - 3)
    v.hdim(q[2], s, yq, (q[3] - 3, 415))
    v.vdim(q[3], q[1], v.P(432, 0)[0], q[2] - 3)
    v.vdim(q[1], 0, v.P(432, 0)[0], (q[2] - 3, 432))
    # zone des interfaces, a l'echelle 1
    xc, yt = 350.0, 276.0
    win = (180.0, 270.0, 275.0, 383.0)
    d = View(S, (xc, yt), 1.0, origin=(s / 2, win[2]), u="-X", window=win)
    d.draw(profiles.back_panel(D), fill=BACK)
    d.draw(profiles.back_labels(D), fill="#4a3518", w=0)
    d.axis(a=s / 2, lo=win[2] - 2, hi=win[3])
    u, bt, sv = i.usb, i.buttons, i.service
    w, length = u.panel_slot
    d.hdim(u.x - length / 2, u.x + length / 2, yt + 3.5, u.y)
    d.vdim(u.y - w / 2, u.y + w / 2, xc + 20, u.x)
    px, py = sorted((sv.boot[0], sv.reset[0])), sv.boot[1]
    d.hdim(px[0], px[1], d.P(0, 309)[1], py + sv.label_dy + sv.label_h)          # sous les reperes graves
    d.dia(px[0], py, sv.hole_d, d.P(207, py + 3), "RESET, BOOT")
    d.vdim(u.y, py, xc - 24, (u.x + length / 2, px[1] + sv.hole_d / 2))
    xb = sorted(bt.x)
    for lo, hi in zip(xb, xb[1:]):
        d.hdim(lo, hi, d.P(0, 347)[1], bt.y)
    d.vdim(py, bt.y, xc - 38, (px[1] + sv.hole_d / 2, xb[-1] + bt.hole_d / 2))
    d.dia(xb[0], bt.y, bt.hole_d, d.P(198, 333), "boutons")
    S.caption(xc, d.P(0, win[3])[1] - 6, "Détail des interfaces (1:1)")
    S.notes(TAB, 146, [
        "Ordonnées mesurées depuis le bord haut.", "Tout est centré sur l'axe vertical, sauf le creux de la pile.", "",
        "Creux de la pile : fait à la main après le collage de L4,", f"dans l'évidement n° {[name for name, _ in D.pockets].index('pile') + 1} du plan 07.", "",
        f"Aucun trou en face des {len(D.block_screws)} vis du bloc.", "",
        f"Repères gravés : {fmt(D.p.back_panel.label_h)} mm de haut sous les boutons,", f"{fmt(sv.label_h)} mm sous les trous d'épingle (R = RESET, B = BOOT)."], title="Notes")
    return S


# ---------------------------------------------------------- 9 : facade et film
def facade(D: Design, B) -> Sheet:
    S = Sheet(9, "facade", "Façade et film diffusant", "1:2, 2:1, film 1:6", "face", f"PMMA noir {fmt(D.p.facade.t)}, ou aluminium {fmt(D.p.facade.alu_t)}", "1")
    s, g, f, m = D.size, D.p.grid, D.p.facade, D.p.magnets
    x0, y0 = 38.0, 268.0
    v = View(S, (x0, y0), 0.5)
    v.draw(profiles.facade(D), fill=SHEET, w=0.3)
    letters = profiles.facade_letters(D)
    v.draw(profiles.facade_steel(D), w=0.25, color=SOFT, dash=HIDDEN)
    # la grille est celle des puits, que les lettres ne suivent qu'a 0,5 mm pres : ses axes sont imposes
    v.a.update((g.x_first, g.x_last))
    v.b.update((g.y_first, g.y_last))
    top, bot, left, right = y0, y0 - s / 2, x0, x0 + s / 2
    for c in (0, g.cols - 1):
        v.axis(a=D.col_x(c), lo=-4, hi=g.y_first + 14)
    for r in (0, g.rows - 1):
        v.axis(b=D.row_y(r), lo=-4, hi=g.x_first + 14)
    v.hdim(0, g.x_first, top + 7)
    v.hdim(g.x_first, g.x_last, top + 7, 0, f"{g.cols - 1} × {fmt(D.pitch_x)} = {{}}")
    v.hdim(g.x_last, s, top + 7)
    v.hdim(0, s, top + 14)
    v.vdim(0, g.y_first, left - 7)
    v.vdim(g.y_first, g.y_last, left - 7, 0, f"{g.rows - 1} × {fmt(D.pitch_y)} = {{}}")
    v.vdim(g.y_last, s, left - 7)
    v.vdim(0, s, left - 14)
    q = D.minute_positions
    v.hdim(0, q["BL"][0], bot - 7, (s, q["BL"][1]))
    v.hdim(q["BL"][0], q["BR"][0], bot - 7, q["BL"][1], "points des minutes {}")
    v.hdim(q["BR"][0], s, bot - 7, (q["BR"][1], s))
    xm, ym = sorted({p[0] for p in m.positions}), sorted({p[1] for p in m.positions})
    edge = lambda t, inner: s if t in (0, s) else inner             # les bords ont leurs lignes d'attache dehors
    for lo, hi in ((0, xm[0]), (xm[0], xm[1]), (xm[1], xm[2]), (xm[2], s)):
        v.hdim(lo, hi, bot - 14, (edge(lo, ym[2]), edge(hi, ym[2])))
    for lo, hi in ((0, ym[0]), (ym[0], ym[1]), (ym[1], ym[2]), (ym[2], s)):
        v.vdim(lo, hi, right + 7, (edge(lo, xm[2]), edge(hi, xm[2])))
    v.dia(xm[1], ym[0], m.steel_d, v.P(xm[1] + 40, 34), "pastilles, au dos")
    v.dia(*q["TL"], D.p.minutes.dot_d, v.P(92, 20), "minutes")
    # les deux premieres lettres grandies : hauteur, largeur du trait
    k, xc, yc = 2, 324.0, 252.0
    a, b = D.cell(0, 0)
    d = View(S, (xc, yc), k, origin=(a, b), window=(a - 8, a + 8 + D.pitch_x, b - 10, b + 10))
    d.box(a - 8, a + 8 + D.pitch_x, b - 10, b + 10, fill=SHEET, w=0)
    d.draw(letters[0] + letters[1], fill="white", w=0.3)
    first = letters[0][0].bounding_box()
    d.vdim(first.min.Y, first.max.Y, xc - 12, first.min.X, digits=1)
    d.hdim(first.min.X, first.max.X, yc - 23, first.max.Y, digits=1, side=1)
    d.a.update((round(a, 4), round(a + D.pitch_x, 4)))              # colonnes de la grille
    d.hdim(a, a + D.pitch_x, yc + 22, b - 9)
    for x in (a, a + D.pitch_x):
        d.axis(a=x, lo=b - 10, hi=b + 9)
    S.caption(xc + D.pitch_x * k / 2, yc - 32, "Lettres (2:1)")
    # film
    kf, xf, yf = 1 / 6, 318.0, 178.0
    e0, e1 = D.block_rect[0] + f.diffuser_margin, D.block_rect[2] - f.diffuser_margin
    w = View(S, (xf, yf), kf, origin=(e0, e0))
    w.draw(profiles.diffuser(D), fill=FILM)
    w.hdim(e0, e1, yf + 5, e0 + 8)
    w.vdim(e0, e1, xf - 5, e0 + 8)
    r = D.p.block.corner_r - D.p.block.clearance - f.diffuser_margin
    w.radius(e1 - r, e1 - r, r, w.P(330, 330), "4 × R{}")
    S.caption(xf + (e1 - e0) * kf / 2, yf - (e1 - e0) * kf - 6, f"Film diffusant {fmt(f.diffuser_t)} (1:6)", "entier : aucun trou en face des vis ni des aimants")
    web, letter = letter_web(D, [f.language])
    S.notes(TAB, 76, ["Lettres et points découpés au travers. Le DXF fait foi : les",
                      "lettres suivent la grille des puits à 0,5 mm près.",
                      f"Les ponts du {letter} font {fmt(round(web, 1))} mm.",
                      f"{v.count(m.steel_d)} pastilles d'acier Ø{fmt(m.steel_d)} × {fmt(m.steel_t)} collées au dos, en face",
                      f"des aimants. Façade posée à {fmt(D.d_facade_back)} mm du cadre."])
    return S


# -------------------------------------------------------------------- 10 : carte
def carte(D: Design, B) -> Sheet:
    p = D.p.pcb.main
    S = Sheet(10, "carte", "Carte : contour et perçages", "1:2", "face LED", f"FR4 {fmt(p.t)}, 2 couches", "1")
    s, i, e = D.size, D.p.interfaces, D.p.interfaces.esp
    x0, y0 = 35.0, 265.0
    v = View(S, (x0, y0), 0.5)
    v.draw(profiles.pcb_main(D), fill="#dcefe2")
    h = D.LED_SIZE / 2
    for led in D.led_chain:
        v.box(led["x"] - h, led["x"] + h, led["y"] - h, led["y"] + h, fill=LIGHT, w=0.1)
        v._know(led["x"], led["y"])
    for name in ("usb_c", "boutons", "capteur_lumiere", "pile_rtc", "esp32_carte", "poussoirs_service"):
        shapes = B[name].shape.children or [B[name].shape]
        for c in shapes:
            bb = c.bounding_box()
            v.box(bb.min.X, bb.max.X, bb.min.Z, bb.max.Z, w=0.18, color=SOFT, dash=(1.0, 0.6), z=2.5)
    v.box(0, s, 0, s, w=0.18, color=SOFT, dash=PHANTOM, z=1.0)
    c0, c1 = D.pcb_rect[0], D.pcb_rect[2]
    top, bot, left, right = y0, y0 - s / 2, x0, x0 + s / 2
    xs, ys = sorted({q[0] for q in D.block_screws}), sorted({q[1] for q in D.block_screws})
    g = D.p.grid
    v.hdim(xs[2], xs[4], top + 4, ys[2], "vis {}")
    v.hdim(g.x_first, g.x_last, top + 10.5, g.y_first, f"LED {g.cols - 1} × {fmt(D.pitch_x)} = {{}}")
    v.hdim(xs[1], xs[5], top + 17, ys[0], "vis {}")
    v.vdim(ys[2], ys[4], left - 5, xs[2], "vis {}")
    v.vdim(g.y_first, g.y_last, left - 11.5, g.x_first, f"LED {g.rows - 1} × {fmt(D.pitch_y)} = {{}}")
    v.vdim(ys[1], ys[5], left - 18, xs[0], "vis {}")
    a0, b0, a1, b1 = p.antenna_cutout
    r = p.antenna_cutout_r
    v.hdim(s / 2, a0, bot - 5.5, (ys[6], b1 - r))
    v.hdim(a0, a1, bot - 5.5, b1 - r)
    v.vdim(b1, b0, right + 6, a1 - r)
    v.vdim(c1, b1, right + 6, (c1 - 8, a1 - r))
    v.hdim(xs[0], xs[6], bot - 12, ys[5], "vis {}")
    v.vdim(ys[0], ys[6], right + 12.5, xs[5], "vis {}")
    q = D.minute_positions
    v.hdim(q["BL"][0], q["BR"][0], bot - 18.5, q["BL"][1], "LED des minutes {}")
    v.vdim(q["TR"][1], q["BR"][1], right + 19, q["TR"][0], "LED des minutes {}")
    v.hdim(c0, c1, bot - 25, c1 - 8, "contour {}")
    v.vdim(c0, c1, right + 25.5, c1 - 8, "contour {}")
    v.axis(a=s / 2, lo=6, hi=s - 6)
    v.dia(xs[3], ys[0], p.screw_hole_d, v.P(xs[3] + 30, 46), "non métallisés")
    v.radius(c1 - p.corner_r, c0 + p.corner_r, p.corner_r, v.P(c1 - 34, 44), "4 × R{}")
    kx, ky = p.kicad_offset
    items = [("USB-C (axe)", i.usb.x, i.usb.y), ("bouton luminosité", i.buttons.x[0], i.buttons.y), ("bouton 1 min", i.buttons.x[1], i.buttons.y),
             ("bouton 5 min", i.buttons.x[2], i.buttons.y), ("bouton 60 min", i.buttons.x[3], i.buttons.y), ("BOOT", *i.service.boot),
             ("RESET", *i.service.reset), ("capteur de lumière (axe de visée)", i.als.x, i.als.y), ("pile (axe du clip)", i.battery.x, i.battery.y),
             ("ESP32, bout de l'antenne", e.x, e.y_antenna_end), ("LED D1 (lettre haut gauche)", *D.cell(0, 0))]
    rows = [("Élément (au dos, sauf D1)", "x", "y", "x KiCad", "y KiCad")] + [(n, fmt(x), fmt(y), fmt(x + kx), fmt(y + ky)) for n, x, y in items]
    y = S.table(TAB, 285, (49, 16, 18, 18, 18), rows, "lrrrr", step=4.8)
    S.notes(TAB, y - 7, [
        "x, y : depuis le coin haut gauche du cadre (tirets), vu de face.", f"Bord de la carte à {fmt(c0)} mm de ce repère.", "",
        f"Découpe d'antenne {fmt(a1 - a0)} × {fmt(b1 - b0)}, R{fmt(r)} : ni FR4 ni cuivre.", "",
        "En tirets fins : composants du dos liés à la mécanique.", "",
        "Le contour fourni à JLCPCB (Gerber) fait foi pour la carte :", "ce plan sert à la situer dans l'horloge."], title="Notes")
    return S


# ---------------------------------------------------------- 11 : pieces imprimees
def imprimees(D: Design, B) -> Sheet:
    S = Sheet(11, "pieces_imprimees", "Cabochon et support mural", "8:1, 1:2, 2:1", "voir chaque vue", "impression 3D", f"{len(D.p.interfaces.buttons.x)} cabochons, 1 support")
    s, b, c, wb, hg = D.size, D.p.interfaces.buttons, D.cap, D.p.wall_bracket, D.p.interfaces.hang
    # --- support mural, vu du cote de l'horloge
    solid, k, x0, y0 = pm.wall_bracket_solid(D), 0.5, 46.0, 266.0
    at_z = lambda z: _cut(pm.Part("support", solid, PRINT, "bracket"), Plane.XY.offset(z), 0, s, 0, s)
    x1, y1 = wb.x + wb.size, wb.y + wb.size
    # vue par tranches, de la plus profonde a la plus proche ; tirets : logement de la tete de vis, cache
    cavity = Pos(hg.x, wb.y + wb.member_w / 2) * Rectangle(wb.head_cavity, wb.head_cavity)

    def front(view):
        for depth, fill, z in ((wb.t - 0.5, "#c4c4ca", 1.6), (wb.recess_depth + 0.5, "#d9d9dd", 1.8), (0.01, "#ececef", 2.0)):
            view.draw(at_z(depth), fill=fill, w=0.25 if z < 2 else 0.35, z=z)
        view.draw(cavity, w=0.18, dash=HIDDEN, color=SOFT, z=2.4)

    v = View(S, (x0, y0), k, origin=(wb.x, wb.y))
    front(v)
    X = lambda x: v.P(x, 0)[0]
    Y = lambda y: v.P(0, y)[1]
    v.hdim(wb.x, x1, Y(wb.y) + 14, wb.y)
    (r0, r1), (r2, r3) = wb.recess_x
    for lo, hi in ((r0, r1), (r2, r3)):
        v.hdim(lo, hi, Y(wb.y) + 7, wb.y)
    v.hdim(wb.x, wb.x + wb.member_w, Y(y1) - 7, y1)
    v.hdim(wb.x + wb.member_w, x1 - wb.member_w, Y(y1) - 7, y1 - wb.member_w)
    v.vdim(wb.y, y1, X(wb.x) - 14, wb.x)
    v.vdim(wb.y, wb.y + wb.member_w, X(wb.x) - 7, wb.x)
    v.vdim(wb.y + wb.member_w, y1 - wb.member_w, X(wb.x) - 7, wb.x + wb.member_w)
    n = wb.wall_screw_inset
    v.vdim(wb.y, wb.y + n, X(x1) + 7, (x1, x1 - n))
    v.vdim(wb.y + n, y1 - n, X(x1) + 7, x1 - n)
    v.dia(wb.x + n, y1 - n, wb.wall_screw_cbore_d, (X(wb.x + 52), Y(y1 - 62)), f"prof. {fmt(wb.wall_screw_cbore_depth)}, puis Ø{fmt(wb.wall_screw_d)} traversant")
    S.caption(X((wb.x + x1) / 2), Y(y1) - 16, "Support mural, côté horloge (1:2)", "le mur est derrière ; tirets : logement de la tête de vis")
    # coupe dans l'axe : le mur a droite
    xc = 196.0
    q = View(S, (xc, y0), k, origin=(D.d_panel_out, wb.y), u="-Y", v="-Z")
    _across(q, B, ("support_mural",), _at_x(hg.x), wb.y - 5, y1 + 5, -45, 0)
    q.hdim(D.d_panel_out, D.d_panel_out - wb.t, y0 + 7, wb.y)
    q.hdim(D.d_panel_out, D.d_panel_out - wb.conduit_depth, Y(y1) - 7, y1 - 2)
    S.caption(xc + 5, Y(y1) - 16, "Coupe dans l'axe", "mur à droite")
    # trou de serrure
    kk, xk, yk = 2, 258.0, 262.0
    ye = hg.y + wb.keyhole_entry_dy
    d = View(S, (xk, yk), kk, origin=(hg.x, wb.y), window=(hg.x - 14, hg.x + 14, wb.y - 1, wb.y + wb.member_w + 1))
    front(d)
    d.axis(a=hg.x, lo=wb.y - 2, hi=wb.y + wb.member_w + 2)
    d.vdim(ye, hg.y, xk - 34, hg.x)
    d.vdim(wb.y, ye, xk - 34, (hg.x - 14, hg.x))
    d.hdim(hg.x - wb.keyhole_slot_d / 2, hg.x + wb.keyhole_slot_d / 2, d.P(0, wb.y + wb.member_w)[1] - 6, hg.y, side=1)
    h = wb.head_cavity / 2
    d.hdim(hg.x - h, hg.x + h, d.P(0, wb.y + wb.member_w)[1] - 13, wb.y + wb.member_w / 2 + h, "logement {} × " + fmt(wb.head_cavity))
    d.dia(hg.x, ye, wb.keyhole_entry_d, d.P(hg.x + 17, ye - 6))
    S.caption(xk, d.P(0, wb.y + wb.member_w)[1] - 23, "Trou de serrure (2:1)", f"plaque de {fmt(wb.keyhole_plate_t)} mm")

    # --- cabochon, coupe en place
    xb = b.x[1]
    kc, xq, yq = 8, 108.0, 97.0
    z = lambda t: D.d_pcb_back - t                                  # hauteur au dos de la carte -> profondeur
    win = (xb - 8.2, xb + 8.2, D.d_pcb_back + 0.6, z(c.z_top) - 0.2)
    w = View(S, (xq, yq), kc, origin=(xb, z(c.z_top)), v="-Y", window=win)
    _across(w, B, ("pcb_principal", "L4_corps", "fond", "boutons", "cabochons"), _at_y(b.y), xb - 9.9, xb + 9.9, -20, -11)
    w.axis(a=xb, lo=D.d_pcb_back + 0.6, hi=z(c.z_top) - 0.8)
    yt, yl = w.P(0, z(c.z_top))[1], w.P(0, D.d_pcb_back + 0.6)[1]
    xl, xr = w.P(win[0], 0)[0], w.P(win[1], 0)[0]
    for x in (xl, xr):
        S.wave(x, yl, w.P(0, D.d_panel_out)[1] + 1.5)
    ch = b.cap_chamfer
    w.hdim(xb - b.cap_d / 2, xb + b.cap_d / 2, yt + 6, z(c.z_top - ch), "Ø{}")
    w.hdim(xb - b.hole_d / 2, xb + b.hole_d / 2, yt + 13, D.d_panel_out, "trou du fond Ø{}")
    w.hdim(xb - b.skirt_inner_d / 2, xb + b.skirt_inner_d / 2, yl - 6, z(c.fl_bot), "Ø{}")
    w.hdim(xb - b.flange_d / 2, xb + b.flange_d / 2, yl - 13, z(c.fl_bot), "Ø{}")
    w.vdim(z(c.fl_bot), z(c.z_top), xl - 7, (xb - b.flange_d / 2, xb - b.cap_d / 2 + ch))
    w.vdim(z(c.fl_bot), z(c.fl_top), xr + 7, xb + b.flange_d / 2, side=-1)
    w.vdim(z(c.fl_top), D.d_panel_in, xr + 14, (xb + b.flange_d / 2, xb + b.hole_d / 2), "jeu {}")
    w.vdim(D.d_panel_out, z(c.z_top), xr + 7, (win[1], xb + b.cap_d / 2 - ch), side=1)
    S.caption(xq, yl - 23, "Cabochon en place, coupe dans l'axe (8:1)", "face visible en haut ; appuyé, il descend de " + fmt(b.travel) + " mm")
    y = S.notes(214, 112, [f"Logement du poussoir : Ø{fmt(b.socket_d)}, {fmt(c.z_seat - c.fl_bot)} de profondeur.",
                           f"Jupe : Ø{fmt(b.skirt_inner_d)}, {fmt(c.cav_top - c.fl_bot)} de profondeur.", f"Chanfrein du bord visible : {fmt(ch)}.",
                           "Collerette contre le plateau, sans supports."], title="Cabochon")
    S.notes(214, y - 3, [f"Allègements : {fmt(wb.recess_depth)} de profondeur.", f"Passage du câble : {fmt(wb.conduit_w)} × {fmt(wb.conduit_depth)}, en bas.",
                         f"Vis d'accroche à {fmt(hg.y - wb.y)} du haut du support.", "Face côté mur contre le plateau."], title="Support mural")
    return S


# ------------------------------- a la suite : facades des autres langues, deux par feuille
def facades(D: Design, codes: list[str], number: int) -> Sheet:
    s, g, f = D.size, D.p.grid, D.p.facade
    S = Sheet(number, "facades", "Façades en " + " et en ".join(D.languages[c]["nom"] for c in codes), "1:2,5, 2:1", "face",
              f"PMMA noir {fmt(f.t)}, ou aluminium {fmt(f.alu_t)}", "à la place du plan 09")
    for q, code in enumerate(codes):
        x0, y0, k, r = 25.0 + 197.0 * q, 278.0, 1 / 2.5, g.well_d / 2
        v = View(S, (x0, y0), k)
        v.draw(profiles.facade(D, code), fill=SHEET, w=0.3)
        v.draw(profiles.facade_steel(D), w=0.18, color=SOFT, dash=HIDDEN)
        S.caption(x0 + s * k / 2, y0 - s * k - 7, f"En {D.languages[code]['nom']}", f"facade_{code}.dxf")
        # une lettre qui porte un signe, grandie dans son puits
        faces = profiles.facade_letters(D, code)
        text, at, both = next(((t, D.cells[n], faces[n]) for n, t in enumerate(sum(D.languages[code]["letters"], [])) if len(profiles.names(t)) > 1), ("", None, None))
        if not text:
            continue
        a, b = at
        xc, yc = 62.0 + 105 * q, 48.0
        d = View(S, (xc, yc), 2, origin=at)
        d.draw([Pos(a, b) * Circle(r)], fill=SHEET, w=0.18, color=SOFT, dash=HIDDEN)
        d.draw(both, fill="white", w=0.3)
        mark = both[-1].bounding_box()
        d.hdim(mark.min.X, mark.max.X, yc + 2 * r + 4, mark.min.Y, digits=1, side=1)
        d.vdim(mark.min.Y, mark.max.Y, xc + 2 * r + 5, mark.max.X, digits=1)
        S.caption(xc, yc - 2 * r - 6, f"{text} (2:1)", f"en tirets : puits Ø{fmt(g.well_d)}")
    S.notes(TAB, 74, ["Mêmes plaque, points et pastilles que la façade du plan 09 :", "seules les lettres changent. Le DXF fait foi."])
    return S


SHEETS = (ensemble, coupe, details, cadre, panneau_l1, panneau_l2, cale_l4, fond, facade, carte, imprimees)


def export(D: Design, built, pdf: Path) -> Path:
    """Dessine toutes les feuilles et les ecrit dans un seul PDF."""
    others = [code for code in D.languages if code != D.p.facade.language]
    with rc_context(RC):
        sheets = [make(D, built) for make in SHEETS]
        sheets += [facades(D, others[k:k + 2], len(SHEETS) + 1 + k // 2) for k in range(0, len(others), 2)]
        return save(sheets, Path(pdf), D.p.meta.name, D.p.meta.revision)
