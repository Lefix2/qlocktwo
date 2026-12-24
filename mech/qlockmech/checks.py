"""Controles de coherence du modele (jeux, alignements, interferences).

Chaque controle renvoie (ok, libelle, detail). Lance par ``python -m qlockmech check``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import combinations

import numpy as np
from build123d import Circle, Kind, Pos, Rectangle, SlotOverall, offset

from . import profiles
from .design import REPO_ROOT, Box, Design
from .parts import RHO_ALU, RHO_PMMA, RHO_STEEL, SERVICE_SWITCH_SIZE, Part

# hauteur maximale des petits composants (0402, pattes, soudures) autour des boutons
SMALL_PARTS_H = 0.6

# tenue de l'accroche murale : valeurs prudentes, faute d'essai publie sur du MDF de 3 mm
CLOCK_KG = 4.0                 # modele (parts.mass_text), facade en aluminium, + cuivre, soudure, petits composants, colle
MDF_BEARING = 30.0             # MPa, rupture en pression locale autour de la vis et de l'ecrou
MDF_PUNCH = 3.0                # MPa, cisaillement du fond sur le pourtour de l'ecrou
GLUE_SHEAR = 1.0               # MPa, colle et fibres sur les flancs de l'ecrou

# vis a bois dans la face du MDF : arrachement par mm2 de (diametre x longueur), ordre de grandeur
MDF_WITHDRAWAL = 15.0          # N/mm2

# traction d'un aimant en neodyme de 19.7 x 4.5 a travers le film, sur une pastille d'acier de 30 x 0.3, en N. Calcul de
# champ axisymetrique (acier sature compris), pas une mesure ; le meme calcul donne 77 N pour un disque N42
# de 20 x 5 sur acier epais, annonce entre 63 et 81 N par les vendeurs
MAGNET_PULL = 11.7
FILM_FRICTION = 0.25           # acier sur film plastique, a sec


@dataclass
class Result:
    ok: bool
    label: str
    detail: str

    def __str__(self) -> str:
        return f"[{'OK' if self.ok else 'KO'}] {self.label} : {self.detail}"


# --------------------------------------------------------------- utilitaires
def _dist(a, b) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _box(x: float, y: float, w: float, h: float) -> Box:
    return (x - w / 2, y - h / 2, x + w / 2, y + h / 2)


def _box_gap(box: Box, pt, r: float = 0.0) -> float:
    """Distance entre un rectangle et un disque (pt, r) ; negative s'ils se recouvrent."""
    bx0, by0, bx1, by1 = box
    dx = max(bx0 - pt[0], 0.0, pt[0] - bx1)
    dy = max(by0 - pt[1], 0.0, pt[1] - by1)
    if dx == 0.0 and dy == 0.0:                 # centre dans le rectangle
        return -min(pt[0] - bx0, bx1 - pt[0], pt[1] - by0, by1 - pt[1]) - r
    return math.hypot(dx, dy) - r


def _box_box_gap(a: Box, b: Box) -> float:
    """Distance entre deux rectangles (0 s'ils se touchent ou se recouvrent)."""
    dx = max(b[0] - a[2], a[0] - b[2], 0.0)
    dy = max(b[1] - a[3], a[1] - b[3], 0.0)
    return math.hypot(dx, dy)


def _rounded_margin(box: Box, r: float, pt) -> float:
    """Distance d'un point interieur au contour d'un rectangle a coins arrondis."""
    bx0, by0, bx1, by1 = box
    dx, dy = min(pt[0] - bx0, bx1 - pt[0]), min(pt[1] - by0, by1 - pt[1])
    if dx < r and dy < r:                       # dans le carre d'un coin : distance a l'arc
        return r - math.hypot(r - dx, r - dy)
    return min(dx, dy)


def _corner_gap(outer: Box, r_out: float, inner: Box, r_in: float) -> float:
    """Jeu sur la diagonale d'un angle entre deux rectangles arrondis emboites."""
    k = 1 / math.sqrt(2)
    co = (outer[0] + r_out, outer[1] + r_out)
    p = (inner[0] + r_in - r_in * k, inner[1] + r_in - r_in * k)
    return r_out - _dist(co, p)


def _area(shape) -> float:
    """Aire d'un resultat booleen 2D ; 0 s'il est vide."""
    try:
        return float(sum(f.area for f in shape.faces()))
    except Exception:
        return 0.0


def _led_gap(D: Design, pt, r: float) -> float:
    """Distance entre un disque (pt, r) et le boitier de LED le plus proche."""
    s = D.LED_SIZE
    return min(_box_gap(_box(led["x"], led["y"], s, s), pt, r) for led in D.led_chain)


def _interference(a, b) -> float:
    try:
        return (a & b).volume
    except Exception:
        return float("nan")


# ------------------------------------------------------------------- facade
def letter_web(D: Design, languages=()) -> tuple[float, str]:
    """(largeur, lettre) du pont le plus etroit laisse entre deux bords d'une meme lettre, dans les facades de ces langues
    (toutes par defaut). Zero si un morceau de la plaque tombait avec la decoupe."""
    distinct = {}
    for code in languages or D.languages:
        texts = (text for row in D.languages[code]["letters"] for text in row)
        distinct |= {text: faces for text, faces in zip(texts, profiles.facade_letters(D, code)) if text not in distinct}
    best = (math.inf, "")
    for letter, faces in distinct.items():
        if any(f.inner_wires() for f in faces) or any(a.distance_to(b) < 1e-6 for a, b in combinations(faces, 2)):
            return 0.0, letter                                      # un contour en entoure ou en coupe un autre
        at, out, wire, along = [], [], [], []
        for w, face in enumerate(faces):                            # bord echantillonne tous les 0,2 mm, normale vers la plaque
            edge = face.outer_wire()
            n = math.ceil(edge.length / 0.2)
            p = np.array([(q.X, q.Y) for q in (edge @ (i / n) for i in range(n))])
            t = np.roll(p, -1, 0) - np.roll(p, 1, 0)
            turn = np.sign(np.sum(p[:, 0] * np.roll(p[:, 1], -1) - np.roll(p[:, 0], -1) * p[:, 1]))
            at.append(p)
            out.append(turn * np.column_stack([t[:, 1], -t[:, 0]]) / np.linalg.norm(t, axis=1, keepdims=True))
            wire.append(np.full(n, w))
            along.append(np.arange(n) / n * edge.length)
        at, out, wire, along = map(np.concatenate, (at, out, wire, along))
        span = at[None] - at[:, None]
        gap = np.linalg.norm(span, axis=2) + 1e-9
        facing = np.einsum("ijk,ik->ij", span, out) / gap
        length = np.array([f.outer_wire().length for f in faces])[wire]
        run = np.abs(along[:, None] - along[None])
        far = (wire[:, None] != wire[None]) | (np.minimum(run, length[:, None] - run) > 8.0)     # pas les deux cotes d'un angle
        gap = np.where((facing > 0.7) & (facing.T > 0.7) & far, gap, math.inf).min()
        best = min(best, (float(gap), letter))
    return best


# ---------------------------------------------------------- accroche murale
def hang_strength(D: Design) -> tuple[float, float, float]:
    """(charge verticale de rupture, bras de levier du basculement, traction admise en bas), en N.

    Poids : la vis et son ecrou sont un corps rigide couche dans le bois (la tige dans le fond,
    l'ecrou dans L4) ; le support pousse la vis au milieu de sa plaque. A la rupture le bois est
    ecrase partout, dans un sens jusqu'a une profondeur x0, dans l'autre au-dela.
    Basculement : on tire le bas de l'horloge, elle pivote sur l'arete haute du support et la
    vis tire l'ecrou vers le mur : il poinconne le fond sur son pourtour, ses flancs sont colles.
    """
    h, wb, t = D.p.interfaces.hang, D.p.wall_bracket, D.p.back_panel.t
    zones = ((0.0, t, h.screw_d), (t, t + h.nut_t, h.nut_af))       # profondeurs, largeur d'appui
    e = wb.keyhole_plate_t / 2

    def crushed(x0):
        force = moment = 0.0
        for a, b, w in zones:
            x = min(max(x0, a), b)
            force += w * (2 * x - a - b)
            moment += w * (2 * x ** 2 - a ** 2 - b ** 2) / 2
        return force, moment

    lo, hi = 0.0, t + h.nut_t
    for _ in range(60):                                             # equilibre des moments au point de charge
        x0 = (lo + hi) / 2
        force, moment = crushed(x0)
        lo, hi = (x0, hi) if moment + force * e < 0 else (lo, x0)
    lever = (D.size - wb.y) / (h.y - wb.y)
    rim = 6 * h.nut_af / math.sqrt(3)
    pull = rim * t * MDF_PUNCH + rim * h.nut_t * GLUE_SHEAR
    return MDF_BEARING * crushed(hi)[0], lever, pull / lever


# ------------------------------------------------------- tenue des vis a bois
def screw_hold(D: Design, pilot: float | None = None) -> float:
    """Arrachement d'une vis dans L4, en N, pour un avant-trou donne.

    La plaque est tout entiere dans la pointe conique : on additionne, tranche par tranche, le
    diametre du filet, reduit quand l'avant-trou a deja enleve une partie du bois entre les filets.
    """
    b, t, n = D.p.block, D.layers["L4"].t, 300
    pilot = b.screw_pilot_d if pilot is None else pilot
    force = 0.0
    for k in range(n):
        d = D.screw_d_at(D.tip_in_back + t * (k + 0.5) / n)
        core = d * b.screw_core_d / b.screw_d
        bite = (d - max(core, pilot)) / (d - core)
        force += MDF_WITHDRAWAL * d * max(0.0, bite) * t / n
    return force


# ----------------------------------------------------- percages des panneaux
def _block_edge_margin(D: Design, pt) -> float:
    """Distance d'un point au contour du bloc (coins arrondis compris)."""
    return _rounded_margin(D.block_rect, D.p.block.corner_r - D.p.block.clearance, pt)


def panel_holes(D: Design, layer: str) -> list[tuple[str, tuple, float]]:
    """(famille, centre, diametre) de tous les percages ronds d'un panneau du bloc.

    Pour L1 le trou de vis est au diametre de la fraisure ; les aimants ne sont que dans L1.
    """
    g, m, blk = D.p.grid, D.p.magnets, D.p.block
    out = [("puits", c, g.well_d) for c in D.cells]
    out += [("puits minute", c, D.p.minutes.well_d) for c in D.minute_positions.values()]
    front = layer == "L1"
    out += [("aimant", tuple(p), m.hole_d) for p in m.positions if front]
    out += [("vis", p, blk.screw_sink_d if front else blk.screw_clear_d) for p in D.block_screws]
    return out


def family_margin(D: Design, layer: str, family: str) -> tuple[float, tuple, str]:
    """Plus petite epaisseur de matiere autour des percages d'une famille : (mm, ou, contre quoi)."""
    holes = panel_holes(D, layer)
    best = (float("inf"), None, "")
    for k, (fam, c, d) in enumerate(holes):
        if fam != family:
            continue
        for j, (fam2, c2, d2) in enumerate(holes):
            if j == k:
                continue
            m = _dist(c, c2) - d / 2 - d2 / 2
            if m < best[0]:
                best = (m, c, fam2)
        e = _block_edge_margin(D, c) - d / 2
        if e < best[0]:
            best = (e, c, "bord du bloc")
    return best


def back_footprints(D: Design) -> list[tuple[str, Box]]:
    """Emprise rectangulaire (majorante) de chaque composant soude au dos de la carte."""
    i = D.p.interfaces
    u, b = i.usb, i.buttons
    w, h = u.body[1], u.body[0] + 1.4                       # embase de l'USB-C (voir parts.usb_c)
    if u.long_axis == "y":
        w, h = h, w
    ux = max([w / 2] + [abs(p[0] - u.x) + r for p, r in D.usb_through_pads()])
    uy = max([h / 2] + [abs(p[1] - u.y) + r for p, r in D.usb_through_pads()])
    out = [("module ESP32", D.esp_rect), ("USB-C", _box(u.x, u.y, 2 * ux, 2 * uy))]
    out += [(f"cabochon {lab}", _box(x, b.y, b.flange_d, b.flange_d)) for x, lab in zip(b.x, b.labels)]
    out += [(name, _box(p[0], p[1], SERVICE_SWITCH_SIZE, SERVICE_SWITCH_SIZE))
            for name, p in zip(("poussoir BOOT", "poussoir RESET"), profiles.service_points(D))]
    out.append(("capteur de lumiere", _box(i.als.x, i.als.y, i.als.body[0], i.als.body[1])))
    out.append(("clip de pile", _box(i.battery.x, i.battery.y, i.battery.body[0], i.battery.body[1])))
    return out


def run(D: Design, parts: dict[str, Part] | None = None) -> list[Result]:
    R: list[Result] = []
    i, g, blk, L, Q = D.p.interfaces, D.p.grid, D.p.block, D.layers, D.panels
    bp, pm, m, cv = D.p.back_panel, D.p.pcb.main, D.p.magnets, D.p.cavities
    x0, y0, x1, y1 = D.pcb_rect
    screws, gap = D.block_screws, D.back_gap
    feet = back_footprints(D)
    pockets = D.pockets
    hang_pt = (i.hang.x, i.hang.y)
    hang_r = i.hang.nut_af / 2 / math.cos(math.pi / 6)        # ecrou d'accroche, sur angles

    def add(ok, label, detail):
        R.append(Result(bool(ok), label, detail))

    def fam(layer, family, mini, label):
        mm_, where, what = family_margin(D, layer, family)
        add(mm_ >= mini - 1e-9, label, f"mini {mm_:.2f} mm en ({where[0]:g}, {where[1]:g}), contre : {what}")

    def on_pcb(x, y, margin):
        return x0 + margin <= x <= x1 - margin and y0 + margin <= y <= y1 - margin

    # ------------------------------------------------------------ empilement
    crowns = list(D.crowns.values())
    frame_t, total = sum(lay.t for lay in crowns), D.body_t + D.p.facade.t
    add(21.0 - 1e-6 <= total <= 22.5, "epaisseur du corps",
        f"{D.body_t:g} mm = cadre {' + '.join(f'{lay.t:g}' for lay in crowns)} + fond {bp.t:g} ; {total:g} avec la facade (originale : 22)")
    film = D.p.facade.diffuser_t
    steel = D.p.magnets.steel_t + D.p.magnets.steel_glue_t
    add(0.0 <= -D.d_film_front <= 0.3, "bloc et film sous la facade",
        f"L4 {L['L4'].t:g} + carte {pm.t:g} + bloc {D.block_t:g} dans {frame_t:g} mm de cadre : bloc en retrait de {D.block_recess:.2f} mm, "
        f"film de {film:g} : il reste {-D.d_film_front:.2f} mm jusqu'au ras du cadre, pour {steel:g} de pastille et de colle")
    sheets = {lay.t for lay in L.values()} | {q.t for q in Q.values()} | {bp.t}
    add(len(sheets) == 2, "epaisseurs de MDF", f"{len(sheets)} seulement : {' et '.join(f'{t:g} mm' for t in sorted(sheets, reverse=True))}")
    under = {
        "module ESP32": i.esp.body[2],
        "capteur de lumiere": i.als.body[2],
        "poussoirs BOOT / RESET": i.service.switch_h,
    }
    tallest = max(under, key=under.get)
    btn_diag = math.hypot(i.buttons.body[0], i.buttons.body[1])
    add(gap - under[tallest] >= 0.4 and i.buttons.hole_d > btn_diag + 1.0, "profondeur des evidements de L4",
        f"{gap:.2f} mm jusqu'au fond, plus haut composant (hors pile) = {tallest} ({under[tallest]:g}), marge {gap - under[tallest]:.2f} ; "
        f"le corps des poussoirs ({i.buttons.body[2]:g}) est en face du trou d{i.buttons.hole_d:g} du fond")
    bat = i.battery
    bat_margin, bat_left = gap + bat.fond_recess - bat.body[2], bp.t - bat.fond_recess
    add(bat_margin >= 0.2 - 1e-9 and bat_left >= 2.0, "clip de pile dans son evidement",
        f"clip de {bat.body[2]:g} pour {gap:g} mm : fond a creuser de {bat.fond_recess:g} mm de l'interieur dans cet evidement, "
        f"marge {bat_margin:.2f} mm, il reste {bat_left:g} mm de fond")

    # --------------------------------------------------- bloc / cadre / carte
    bx0, by0, bx1, by1 = D.block_rect
    fw = D.p.body.frame_w
    r_open, r_block = blk.corner_r, blk.corner_r - blk.clearance
    add(0.15 <= blk.clearance <= 0.6 and r_block >= 3.0, "bloc dans le cadre",
        f"bloc {bx1 - bx0:g} x {by1 - by0:g}, jeu {blk.clearance:g} mm par cote, angles r{r_block:g} dans r{r_open:g}, cadre de {fw:g} mm")
    ec = pm.edge_clearance
    opening = profiles.frame_opening(D)
    side = min(x0 - D.frame_rect[0], y0 - D.frame_rect[1], D.frame_rect[2] - x1, D.frame_rect[3] - y1)
    diag = _corner_gap(D.frame_rect, r_open, D.pcb_rect, pm.corner_r)
    fits = _area(profiles.pcb_outline(D, ec - 1e-3) - opening) < 1e-6
    add(fits and side >= ec - 1e-9, "carte dans l'ouverture du cadre",
        f"carte {pm.w:g} x {pm.h:g} : jeu {side:g} mm sur les cotes, {diag:.2f} mm dans les angles (demande : {ec:g})")
    inset = min(x0 - bx0, y0 - by0, bx1 - x1, by1 - y1)
    inset_c = _corner_gap(D.block_rect, r_block, D.pcb_rect, pm.corner_r)
    hidden = _area(profiles.pcb_outline(D) - profiles.block_outline(D)) < 1e-6
    add(hidden and inset >= 0.3, "carte en retrait du contour du bloc",
        f"{inset:.2g} mm sur les cotes, {inset_c:.2f} mm dans les angles : le bloc recouvre toute la carte")
    fm = D.p.facade.diffuser_margin
    cover = [(c, g.well_d) for c in D.cells] + [(c, D.p.minutes.well_d) for c in D.minute_positions.values()]
    cover += [(p, blk.screw_sink_d) for p in screws] + [(tuple(p), m.hole_d) for p in m.positions]
    film_m = min(_block_edge_margin(D, c) - fm - d / 2 for c, d in cover)
    film_faces = profiles.diffuser(D).faces()
    add(film_m >= 2.0 and len(film_faces) == 1 and not film_faces[0].inner_wires(), "film diffusant",
        f"d'une seule piece, sans aucun trou : il couvre les {len(D.cells) + 4} puits, les {len(screws)} tetes de vis et les "
        f"{len(m.positions)} aimants (marge {film_m:.1f} mm), en retrait de {fm:g} mm du bord du bloc")

    # ------------------------------------------------------------------ grille
    wall_x, wall_y = D.pitch_x - g.well_d, D.pitch_y - g.well_d
    add(wall_x >= 3.0 and wall_y >= 3.0, "cloisons entre puits", f"{wall_x:.2f} mm (horiz.), {wall_y:.2f} mm (vert.)")
    grids = {code: q["letters"] for code, q in D.languages.items()}
    add(all(len(rows) == g.rows and all(len(r) == g.cols for r in rows) for rows in grids.values()), "grilles de lettres",
        f"{g.rows} rangees x {g.cols} colonnes : {', '.join(grids)}")
    add(len(D.led_chain) == g.rows * g.cols + 4, "chaine de LED",
        f"{len(D.led_chain)} LED sur la carte unique ({g.rows * g.cols} lettres + 4 minutes)")
    led_diag = D.LED_SIZE * math.sqrt(2)
    add(led_diag < D.p.minutes.well_d, "LED minute dans son puits", f"diagonale {led_diag:.2f} < d{D.p.minutes.well_d:g}")
    fam("L2", "puits minute", 3.0, "puits des minutes : matiere autour")
    # vu a travers un puits, un trou de la carte ferait une zone sombre et une fuite de lumiere vers l'arriere
    seen = [(_box_gap(tuple(pm.antenna_cutout), p, g.well_d / 2), "decoupe d'antenne", p) for p in D.cells]
    seen += [(_dist(p, q) - (d + pm.screw_hole_d) / 2, "trou de vis", p) for q in screws
             for p, d in [(p, g.well_d) for p in D.cells] + [(p, D.p.minutes.well_d) for p in D.minute_positions.values()]]
    near = min(seen, key=lambda t: t[0])
    add(near[0] >= 1.5, "puits de lumiere : aucun trou de la carte en vue",
        f"mini {near[0]:.2f} mm entre un puits, en ({near[2][0]:g}, {near[2][1]:g}), et le bord d'un trou de la carte ({near[1]})")

    # ---------------------------------------------------------- les 16 vis
    rim, inner = D.rim_screws, D.inner_screws
    add(len(screws) == 16 and len(inner) == 4, "vis traversantes",
        f"{len(screws)} vis a bois {blk.screw_d:g} x {blk.screw_len:g} a tete fraisee : {len(rim)} au pourtour, {len(inner)} entre les puits")
    fam("L1", "vis", 3.0, "vis : matiere autour des fraisures (panneau L1)")
    fam("L2", "vis", 3.0, "vis : matiere autour des trous (panneau L2)")
    sink_t = (blk.screw_sink_d - blk.screw_clear_d) / 2
    add(0.0 <= D.head_recess <= 0.4 and sink_t <= Q["L1"].t - 2.0 and blk.screw_clear_d - blk.screw_d >= 0.3, "vis : tete noyee dans le bloc",
        f"tete d{blk.screw_head_d:g} dans une fraisure d{blk.screw_sink_d:g} a 90 deg, profonde de {sink_t:g} mm : elle reste {D.head_recess:.1f} mm "
        f"sous la face avant ; trous d{blk.screw_clear_d:g} dans L1 et L2, la vis y passe sans mordre")
    hole_edge = min(_rounded_margin(D.pcb_rect, pm.corner_r, p) for p in screws) - pm.screw_hole_d / 2
    hole_led = min(_led_gap(D, p, pm.screw_hole_d / 2) for p in screws)
    add(pm.screw_hole_d - blk.screw_d >= 0.4 and hole_edge >= 4.0 and hole_led >= 3.0, "vis : trous de la carte",
        f"{len(screws)} trous d{pm.screw_hole_d:g} a {hole_edge:.2f} mm du bord de carte et {hole_led:.1f} mm de la LED la plus proche")
    hold, tip, r_s = screw_hold(D), D.tip_in_back, blk.screw_d / 2
    add(hold >= 40.0 and tip >= 1.0 and D.back_left >= 1.0, "vis : prise dans L4 et dans le fond",
        f"la vis traverse L4, sa pointe finit {tip:.1f} mm dans le fond, qui n'est pas perce : il en reste {D.back_left:.1f} ; "
        f"avant-trou d{blk.screw_pilot_d:g} dans L4, environ {hold:.0f} N par vis "
        f"({screw_hold(D, blk.screw_core_d):.0f} avec un avant-trou d{blk.screw_core_d:g} : seule la pointe conique mord)")
    out_len = D.d_block_front - D.d_panel_out - D.head_recess
    add(out_len - blk.screw_len_max >= 0.3, "vis : longueur reelle",
        f"a mesurer, {blk.screw_len_max:g} mm au plus : a partir de {out_len:.1f} mm la pointe sortirait derriere l'horloge")
    l4_pocket = min(((_box_gap(box, p, r_s), name) for name, box in pockets for p in screws), key=lambda t: t[0])
    l4_hang = min(_dist(p, hang_pt) for p in screws) - r_s - hang_r
    l4_edge = min(min(p[0] - bx0, p[1] - by0, bx1 - p[0], by1 - p[1]) for p in screws) - r_s
    add(l4_pocket[0] >= 5.0 and l4_hang >= 5.0 and l4_edge >= 5.0, "vis : matiere autour dans L4",
        f"mini {l4_pocket[0]:.1f} mm d'un evidement ({l4_pocket[1]}), {l4_hang:.1f} mm de l'ecrou d'accroche, "
        f"{l4_edge:.1f} mm du bord de la plaque")

    # ----------------------------------------------------- plaque evidee L4
    cutout = tuple(pm.antenna_cutout)
    plate = profiles.plate_L4(D)
    holes = profiles.l4_pockets(D)
    void = holes[0] + holes[1:]
    misfits = []
    for name, box in feet:
        cx, cy, w, h = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2, box[2] - box[0], box[3] - box[1]
        if name.startswith("cabochon"):             # collerette ronde
            grown = Pos(cx, cy) * Circle(w / 2 + cv.margin)
        else:
            grown = Pos(cx, cy) * Rectangle(w + 2 * cv.margin, h + 2 * cv.margin)
        if _area(grown - void) > 1e-6:
            misfits.append(name)
    add(not misfits, "plaque L4 : composants du dos dans un evidement",
        f"{len(feet)} emprises (module, USB-C, cabochons, poussoirs, capteur, pile) a plus de {cv.margin:g} mm du MDF"
        if not misfits else "hors evidement : " + ", ".join(misfits))
    edge = min(min(box[0] - bx0, box[1] - by0, bx1 - box[2], by1 - box[3]) for _, box in pockets)
    webs = [(_box_box_gap(a, b_), na, nb) for k, (na, a) in enumerate(pockets) for nb, b_ in pockets[k + 1:]]
    web = min(((g_, na, nb) for g_, na, nb in webs if g_ > 1e-9), key=lambda t: t[0])
    hang_web = min(_box_gap(box, hang_pt, hang_r) for _, box in pockets)
    add(len(plate.faces()) == 1 and edge >= 10.0 and web[0] >= 4.0 and hang_web >= 8.0,
        "plaque L4 : une seule piece, dans le cadre",
        f"{bx1 - bx0:g} x {by1 - by0:g} mm comme le bloc, {len(pockets)} evidements a plus de {edge:.0f} mm du bord, cloison mini "
        f"{web[0]:.1f} mm ({web[1]} / {web[2]}), ecrou d'accroche a {hang_web:.1f} mm de l'evidement le plus proche")
    half_a, half_b = profiles.frame_halves(D)
    ring, tail = profiles.frame(D), D.p.body.dovetail
    lost = _area(ring) - _area(half_a) - _area(half_b)
    whole = _area(half_a & half_b) < 1e-6 and _area(half_a - ring) < 1e-6 and 0.0 < lost < 2.1 * tail.play * (2 * tail.depth + tail.head)
    held = all(_area(half_a & (Pos(dx, dy) * half_b)) > 0.1 for dx, dy in ((0.6, 0.0), (0.0, 0.3), (0.0, -0.3)))
    cheek = (fw - tail.head) / 2 - tail.play
    add(whole and held and min(cheek, tail.neck / 2) >= 2.5, "couronne L3 en deux equerres",
        f"identiques, elles refont le contour des couronnes L1 et L2 ; queues d'aronde de {tail.neck:g} a {tail.head:g} mm sur {tail.depth:g}, "
        f"jeu {tail.play:g} par cote, {cheek:.1f} mm de bois de chaque cote du logement ; raccords sur les chants haut et bas, "
        f"a {D.size - profiles.half_joint(D):g} mm d'un angle")
    square, on_sheet = profiles.body_square(D), profiles.half_on_sheet(D)
    apart = _area(offset(square, amount=D.p.laser.gap - 0.01, kind=Kind.INTERSECTION) & on_sheet) < 1e-6
    size = (square + on_sheet).bounding_box().size
    stock = D.p.laser.stock
    add(apart and size.X <= stock[0] - 10.0 and size.Y <= stock[1] - 10.0, "plaques de 5 mm",
        f"couronne, panneau du bloc et une equerre, a {D.p.laser.gap:g} mm au moins de la couronne : {size.X:g} x {size.Y:g}, "
        f"dans du {stock[0]:g} x {stock[1]:g}")
    pcb_area = _area(profiles.pcb_main(D))
    held = _area(profiles.pcb_main(D) & plate)
    u = i.usb
    usb_box = next(box for name, box in pockets if box[0] < u.x < box[2] and box[1] < u.y < box[3])
    usb_support = min(u.x - usb_box[0], usb_box[2] - u.x, u.y - usb_box[1], usb_box[3] - u.y)
    add(held / pcb_area >= 0.85 and usb_support <= 12.0, "plaque L4 : appui de la carte",
        f"{100 * held / pcb_area:.0f} % du dos de la carte porte sur L4 ; le MDF passe a {usb_support:.1f} mm "
        f"de l'axe de l'USB-C (reprise de l'effort quand on debranche)")

    # --------------------------------------------------------------- aimants
    fam("L1", "aimant", 3.0, "aimants : matiere autour des trous (panneau L1)")
    l2, n_mag = profiles.panel_L2(D), len(m.positions)
    backed = all(_area(Pos(*p) * Circle(m.hole_d / 2) - l2) < 1e-6 for p in m.positions)
    add(backed and 0.3 <= m.hole_d - m.d <= 1.0 and 0.3 <= D.magnet_glue_t <= 0.8, "aimants : derriere le film",
        f"d{m.d:g} x {m.t:g} dans un trou d{m.hole_d:g} du seul panneau L1, au ras de sa face avant ; L2 est plein derriere, "
        f"{D.magnet_glue_t:.1f} mm d'epoxy entre les deux")
    span = lambda shapes: [(bb.min.X, bb.min.Y, bb.max.X, bb.max.Y) for bb in (q.bounding_box() for q in shapes)]
    marks = [(k, text, box) for code, rows in grids.items() for k, (text, faces) in enumerate(zip(sum(rows, []), profiles.facade_letters(D, code)))
             for box in span(faces)]
    steel_gap = min(_box_gap(box, p, m.steel_d / 2) for p in m.positions for box in [*span(profiles.facade_dots(D)), *(q[2] for q in marks)])
    add(steel_gap >= 1.0 and m.steel_d >= m.d + 8.0 and 0.0 <= D.d_facade_back <= 0.25, "facade : pastilles en face des aimants",
        f"{n_mag} pastilles d'acier d{m.steel_d:g} x {m.steel_t:g} collees au dos, a {steel_gap:.1f} mm des lettres et des points de toutes les facades ; "
        f"posees sur le film, elles laissent la facade a {D.d_facade_back:.2f} mm du cadre")
    fac = D.p.facade
    web, letter = letter_web(D)
    add(web >= 1.0, "facades : ponts des lettres", f"{web:.1f} mm au plus etroit ({letter}), pour tenir le coeur des lettres decoupees")
    reach, letter = max((math.hypot(*(max(abs(box[j] - D.cells[k][j]), abs(box[j + 2] - D.cells[k][j])) for j in (0, 1))), text) for k, text, box in marks)
    add(reach <= g.well_d / 2 - 0.2, "facades : lettres devant leur puits",
        f"la plus etendue ({letter}) va a {reach:.1f} mm du centre, pour un puits de rayon {g.well_d / 2:g}")
    plate_area, steel_g = _area(profiles.facade(D)), n_mag * math.pi * m.steel_d ** 2 / 4 * m.steel_t * RHO_STEEL
    weight_n = {"PMMA": plate_area * fac.t * RHO_PMMA, "aluminium": plate_area * fac.alu_t * RHO_ALU}
    weight_n = {kind: 9.81e-6 * (g + steel_g) for kind, g in weight_n.items()}
    grip = n_mag * MAGNET_PULL
    slide = {kind: FILM_FRICTION * grip / w for kind, w in weight_n.items()}
    add(min(slide.values()) >= 2.0 and len(screws) * hold >= 5.0 * grip, "facade : tenue par les aimants",
        f"retenue par le seul frottement sur le film, sous {grip:.0f} N de serrage : facteur {slide['PMMA']:.1f} en PMMA de {fac.t:g} mm "
        f"({weight_n['PMMA']:.0f} N), {slide['aluminium']:.1f} en aluminium de {fac.alu_t:g} mm ({weight_n['aluminium']:.0f} N) ; "
        f"les {len(screws)} vis tiennent {len(screws) * hold:.0f} N quand on arrache la facade")

    # --------------------------------------------------- boutons et cabochons
    b, c = i.buttons, D.cap
    add(c.roof >= 1.2, "cabochon : toit", f"{c.roof:.2f} mm au-dessus du poussoir (h = {b.height:g})")
    add(0.0 <= b.cap_proud <= 0.8, "cabochon : depassement", f"{b.cap_proud:+.2f} mm au-dela du fond (0 = affleurant)")
    add(b.flange_gap >= 0.3, "cabochon : pas de precontrainte",
        f"collerette a {b.flange_gap:g} mm sous la face interieure du fond, bouton relache")
    low = c.fl_bot - b.travel
    add(low - SMALL_PARTS_H >= 0.3, "cabochon : collerette enfoncee",
        f"a {low:.2f} mm du PCB, soit {low - SMALL_PARTS_H:.2f} mm au-dessus de composants de {SMALL_PARTS_H:g} mm")
    body_diag = math.hypot(b.body[0], b.body[1])
    add(b.skirt_inner_d - body_diag >= 0.6 and c.cav_top - b.body[2] - b.travel >= 0.2 and (b.cap_d - b.skirt_inner_d) / 2 >= 0.8,
        "cabochon : jupe autour du poussoir",
        f"d{b.skirt_inner_d:g} pour une diagonale de {body_diag:.2f}, paroi {(b.cap_d - b.skirt_inner_d) / 2:g} mm, "
        f"{c.cav_top - b.body[2] - b.travel:.2f} mm au-dessus du corps (enfonce)")
    add(b.socket_d - b.plunger_d >= 0.6 and c.z_seat - c.cav_top >= 0.8, "cabochon : logement du poussoir",
        f"d{b.socket_d:g} pour un poussoir d{b.plunger_d:g}, {c.z_seat - c.cav_top:.1f} mm de profondeur")
    pitch = min(abs(u - v) for k, u in enumerate(b.x) for v in b.x[k + 1:])
    add(0.4 <= b.hole_d - b.cap_d <= 1.0 and b.flange_d - b.hole_d >= 2.0 and pitch - b.flange_d >= 3.0, "trous des boutons",
        f"d{b.hole_d:g} pour un cabochon d{b.cap_d:g}, collerette d{b.flange_d:g} (pas {pitch:g})")
    add(c.fl_bot >= 0.0 and c.height >= 3.0, "cabochon : impression",
        f"hauteur {c.height:.2f} mm, collerette contre le plateau, sans supports")

    # ------------------------------------------------------------------ USB-C
    usb = i.usb
    proud_usb = usb.height - D.panel_out_height
    add(-0.2 <= proud_usb <= 0.6, "embouchure USB-C / fond", f"{proud_usb:+.2f} mm au-dela du fond (0 = affleurant)")
    add(usb.panel_slot[0] - usb.body[0] >= 0.5 and usb.panel_slot[1] - usb.body[1] >= 0.5,
        "lumiere USB-C", f"{usb.panel_slot[0]:g} x {usb.panel_slot[1]:g} pour coque {usb.body[0]:g} x {usb.body[1]:g}, grand axe {usb.long_axis}")
    in_well = min(max(g.well_d / 2 - _dist(pt, cell) - r for cell in D.cells) for pt, r in D.usb_through_pads())
    leg_free = pm.t - D.USB_LEG_LEN
    where = "dans un puits" if in_well >= 0.2 else "sur la cloison entre deux puits"
    relief_r = usb.leg_relief_d / 2
    leg_pad = max(r for _, r in D.usb_through_pads()[:len(D.USB_LEGS)])
    legs = [p for p, _ in D.usb_through_pads()[:len(D.USB_LEGS)]]
    leg_screw = min(_dist(p, q) for p in legs for q in screws) - relief_r - blk.screw_clear_d / 2
    add((in_well >= 0.2 or leg_free >= 0.3) and relief_r >= leg_pad and leg_screw >= 5.0, "pattes traversantes de l'USB-C",
        f"{where}, longues de {D.USB_LEG_LEN:g} mm : elles s'arretent {leg_free:.2f} mm avant la face LED ; "
        f"percage d{usb.leg_relief_d:g} du panneau L2 en face de chacune, pour la soudure")

    # ------------------------------------------------- lumieres dans le fond
    wb = D.p.wall_bracket
    kx0, ky0, kx1, ky1 = wb.x, wb.y, wb.x + wb.size, wb.y + wb.size
    win = (kx0 + wb.member_w, ky0 + wb.member_w, kx1 - wb.member_w, ky1 - wb.member_w)
    sv = i.service
    pts = profiles.service_points(D)
    along_x = usb.long_axis == "x"
    slot_x, slot_y = (usb.panel_slot[1] / 2, usb.panel_slot[0] / 2) if along_x else (usb.panel_slot[0] / 2, usb.panel_slot[1] / 2)
    under_usb = min(p[1] for p in pts) - sv.hole_d / 2 - (usb.y + slot_y)
    aligned = (abs(pts[0][1] - pts[1][1]) < 1e-6 and abs((pts[0][0] + pts[1][0]) / 2 - usb.x) < 1e-6
               and all(abs(p[0] - usb.x) <= slot_x for p in pts))
    apart = _dist(pts[0], pts[1]) - sv.hole_d
    btn = [(x, b.y) for x in b.x]
    clear = min(_dist(p, q) for p in pts for q in btn) - b.hole_d / 2 - sv.hole_d / 2
    in_win = min(min(p[0] - win[0], win[2] - p[0], p[1] - win[1], win[3] - p[1]) for p in pts) - sv.hole_d / 2
    reach = D.panel_out_height - sv.switch_h
    add(aligned and under_usb >= 3.0 and apart >= 3.0 and clear >= 3.0 and in_win >= 5.0
        and all(on_pcb(p[0], p[1], 3) for p in pts) and sv.hole_d <= SERVICE_SWITCH_SIZE - 2.0,
        "trous d'epingle BOOT / RESET",
        f"d{sv.hole_d:g}, alignes sous le port USB a {under_usb:.2f} mm de sa lumiere, {apart:.1f} mm entre eux, "
        f"dans la fenetre du support, poussoir a {reach:.1f} mm de profondeur")
    panel = profiles.back_panel(D)
    lab_faces = profiles.back_labels(D)
    labels = lab_faces[0] + lab_faces[1:]
    lb = labels.bounding_box()
    solid_ok = _area(labels - panel) < 1e-6
    near_c = [Pos(x, b.y) * Circle(b.hole_d / 2 + 1.0) for x in b.x]
    near_c += [Pos(*p) * Circle(sv.hole_d / 2 + 1.0) for p in pts]
    near_c.append(Pos(usb.x, usb.y) * SlotOverall(2 * max(slot_x, slot_y) + 2.0, 2 * min(slot_x, slot_y) + 2.0,
                                                 rotation=0 if along_x else 90))
    near = near_c[0] + near_c[1:]
    add(solid_ok and _area(labels & near) < 1e-6, "reperes graves sur le fond",
        f"{len(b.labels)} reperes de {bp.label_h:g} mm sous les boutons, {len(sv.labels)} de {sv.label_h:g} mm sous BOOT / RESET "
        f"(y = {lb.min.Y:.1f} .. {lb.max.Y:.1f}), a plus de 1 mm de tout percage")
    sq = profiles.body_square(D)
    through = (sq - panel) & (sq - profiles.pcb_main(D))
    n_open = len(b.x) + len(pts) + 3
    add(_area(through - profiles.panel_L2(D)) < 1e-6, "aucun trou ne traverse l'horloge",
        f"les {n_open} ouvertures du fond donnent sur la carte ou sur le MDF du bloc ; plus de tourillon ni de fenetre de pile")

    # -------------------------------------------------------- accroche murale
    hg, k = i.hang, D.hang
    hang_max, hang_min = hg.nut_af - hg.nut_pocket_af, hg.nut_af_min - hg.nut_pocket_af
    add(0.05 <= hang_max <= 0.2 and hang_min >= -0.15 and abs(k.nut_z1 - gap) < 1e-9 and k.nut_z0 >= 0.2 - 1e-9, "accroche : ecrou dans L4",
        f"M{hg.screw_d:g} bas de {hg.nut_t:g} mm, logement de {hg.nut_pocket_af:g} sur plats (serrage {hang_min:+.2f} a {hang_max:+.2f} mm) ; "
        f"il s'appuie sur le fond, a {k.nut_z0:.1f} mm de la carte")
    add(k.engaged >= 2.0 and k.z_tip >= 0.5 and 0.1 <= hg.panel_hole_d - hg.screw_d <= 0.4, "accroche : vis",
        f"M{hg.screw_d:g} x {hg.screw_len:g} dans un trou d{hg.panel_hole_d:g} du fond, tete a {wb.keyhole_plate_t + hg.head_play:g} mm : "
        f"{k.engaged:.1f} mm en prise, le bout s'arrete a {k.z_tip:.1f} mm de la carte")
    crush, lever, pull = hang_strength(D)
    weight = CLOCK_KG * 9.81
    add(crush / weight >= 5.0, "accroche : poids de l'horloge",
        f"{CLOCK_KG:g} kg soit {weight:.0f} N, pour {crush:.0f} N a la rupture du bois autour de la vis : facteur {crush / weight:.1f} "
        f"(charge permanente : le MDF flue, il en faut au moins 5)")
    add(pull >= 20.0, "accroche : basculement",
        f"bras de levier {lever:.1f} : l'ecrou poinconnerait le fond pour {pull:.0f} N ({pull / 9.81:.1f} kg) tires en bas de l'horloge "
        f"(hypothese prudente : {MDF_PUNCH:g} MPa dans le MDF)")
    hang_feet = min(((_box_gap(box, hang_pt, hang_r), name) for name, box in feet), key=lambda t: t[0])
    add(hang_feet[0] >= 5.0, "accroche : degagement", f"ecrou a {hang_feet[0]:.1f} mm du composant le plus proche ({hang_feet[1]})")

    # valeurs calculees ici et citees dans la documentation
    fr = lambda v, n=0: f"{v:.{n}f}".replace(".", ",")
    quoted = {
        "mech/README.md": [
            f"{fr(100 * held / pcb_area)} % du dos de la carte", f"| {fr(weight)} N | {fr(crush)} N", f"bras de levier de {fr(lever)} |", f"pour {fr(pull)} N tirés",
            f"| {fr(weight_n['PMMA'])} N en PMMA de {fr(fac.t)} mm, {fr(weight_n['aluminium'])} N en aluminium de {fr(fac.alu_t)} mm | "
            f"marge de {fr(slide['PMMA'], 1)} et {fr(slide['aluminium'], 1)} |",
            f"{fr(hold)} N ; {fr(screw_hold(D, blk.screw_core_d))} N avec un avant-trou de {fr(blk.screw_core_d)} mm"],
        "docs/montage.md": [f"pointe dépassant de {fr(D.tip_in_back, 1)} mm", f"multiplie l'effort par {fr(lever)} "],
    }
    stale = [f"{name} : {q}" for name, qs in quoted.items() for q in qs if q not in " ".join((REPO_ROOT / name).read_text(encoding="utf-8").split())]
    add(not stale, "documentation : tenue citee", "les valeurs calculees ici" if not stale else f"il manque {stale}")

    # ---------------------------------------------------------------- antenne
    esp = i.esp
    ex0, ey0, ex1, ey1 = D.esp_rect
    over = ey1 - max(D.esp_antenna_y, cutout[1])
    side_free = min(ex0 - cutout[0], cutout[2] - ex1)
    beyond = cutout[3] - ey1
    cut_led = min(_box_box_gap(cutout, _box(led["x"], led["y"], D.LED_SIZE, D.LED_SIZE)) for led in D.led_chain)
    cut_edge = min(cutout[0] - x0, cutout[1] - y0, x1 - cutout[2], y1 - cutout[3])
    add(over >= 0.5 * esp.antenna_len and side_free >= 10.0 and beyond >= 10.0 and cut_led >= 3.0 and cut_edge >= 5.0,
        "decoupe d'antenne de la carte",
        f"antenne au-dessus du vide sur {over:.1f} des {esp.antenna_len:g} mm, {side_free:.1f} mm libres de chaque cote et "
        f"{beyond:g} mm au-dela ; decoupe a {cut_led:.1f} mm des LED")
    ant = (esp.x, (D.esp_antenna_y + ey1) / 2)
    screw_ant = min(_dist(ant, p) for p in screws) - blk.screw_head_d / 2
    ant_box = next(box for name, box in pockets if box[0] < ant[0] < box[2] and box[1] < ant[1] < box[3])
    ant_mdf = min(ex0 - ant_box[0], ant_box[2] - ex1, ant_box[3] - ey1)
    add(screw_ant >= 25.0 and ant_mdf >= 10.0 and ant_box[0] <= cutout[0] and ant_box[2] >= cutout[2] and ant_box[3] >= cutout[3],
        "zone d'antenne degagee",
        f"vis la plus proche a {screw_ant:.0f} mm de l'antenne ; L4 est evidee sur toute la decoupe de la "
        f"carte, MDF a {ant_mdf:.1f} mm du module")

    # ---------------------------------------------- interfaces dans la carte
    add(all(on_pcb(x, b.y, 8) for x in b.x) and on_pcb(usb.x, usb.y, 8) and on_pcb(i.als.x, i.als.y, 8)
        and on_pcb(i.hang.x, i.hang.y, 8) and on_pcb(bat.x, bat.y, 12) and on_pcb(esp.x, (ey0 + ey1) / 2, 12),
        "interfaces arriere sur la carte", "boutons, USB-C, capteur, ESP32, pile ; vis d'accroche en face de la carte")
    bat_box = _box(bat.x, bat.y, bat.body[0], bat.body[1])
    bat_esp = _box_box_gap(bat_box, D.esp_rect)
    bat_other = min(((_box_box_gap(bat_box, box), name) for name, box in feet if name not in ("clip de pile", "module ESP32")),
                    key=lambda t: t[0])
    bat_cut = _box_box_gap(bat_box, cutout)
    add(1.0 <= bat_esp <= 20.0 and bat_other[0] >= 5.0 and bat_cut >= 5.0, "pile a cote de l'ESP32",
        f"clip a {bat_esp:.2f} mm du module, {bat_cut:.1f} mm de la decoupe d'antenne, {bat_other[0]:.1f} mm du composant suivant "
        f"({bat_other[1]}) ; pas de trappe")
    esp_clear = min(abs(x - esp.x) for x in b.x) - esp.body[0] / 2 - b.flange_d / 2
    add(esp_clear >= 5.0, "module ESP32 / boutons", f"{esp_clear:.1f} mm entre le module et la collerette la plus proche")

    # --------------------------------------------------------- support mural
    add(ky0 < i.hang.y < ky0 + wb.member_w, "point d'accroche dans le montant haut du support", f"y = {i.hang.y:g}")
    head_z = wb.keyhole_plate_t + hg.head_play + hg.head_h
    drop = -wb.keyhole_entry_dy
    held = drop - wb.keyhole_entry_d / 2                      # bord bas de l'entree, au-dessus du point d'accroche
    cav_top, cav_bot = wb.y + (wb.member_w - wb.head_cavity) / 2, wb.y + (wb.member_w + wb.head_cavity) / 2
    in_cavity = hg.y - drop - hg.head_d / 2 >= cav_top + 0.5 and hg.y + hg.head_d / 2 <= cav_bot - 0.5
    add(head_z < wb.t - 2 and hg.head_d - wb.keyhole_slot_d >= 2.0 and wb.keyhole_entry_d - hg.head_d >= 1.0
        and wb.keyhole_slot_d - hg.screw_d >= 0.3 and held >= 0.6 * hg.head_d / 2 and in_cavity, "tete de vis logee dans le support",
        f"tete d{hg.head_d:g} : passe l'entree d{wb.keyhole_entry_d:g}, descend de {drop:g} mm, retenue par la fente de {wb.keyhole_slot_d:g}, "
        f"depasse de {head_z:.1f} mm dans un support de {wb.t:g} mm")
    add(win[0] < usb.x < win[2] and win[1] + 8 < usb.y < win[3] - 8, "USB-C dans la fenetre du support",
        f"marge basse {win[3] - usb.y:.1f} mm pour la fiche coudee")
    add(abs(usb.x - i.hang.x) < 1e-6, "cable dans l'axe du passage de cable", f"x = {usb.x:g}")
    add(D.esp_antenna_y > ky1 + 5, "antenne hors de l'emprise du support", f"antenne a y > {D.esp_antenna_y:g}, support jusqu'a {ky1:g}")
    add(b.y - b.hole_d / 2 > ky1 + 5, "boutons accessibles sous le support", f"{b.y - b.hole_d / 2 - ky1:.1f} mm plus bas")
    add(i.als.y + i.als.hole_d / 2 < ky0 - 3, "capteur de lumiere au-dessus du support", f"{ky0 - i.als.y:.1f} mm au-dessus")

    # ---------------------------------------------------------- interferences
    if parts is not None:
        back_side = ("esp32_carte", "esp32_blindage", "usb_c", "boutons", "cabochons", "poussoirs_service",
                     "capteur_lumiere", "pile_rtc")
        pairs = [
            # bloc dans le cadre, carte contre le bloc et dans la couronne L3
            ("L1_cadre", "L2_cadre"), ("L2_cadre", "L3_cadre"), ("L3_cadre", "fond"),
            ("L1_bloc", "L1_cadre"), ("L1_bloc", "L2_cadre"), ("L2_bloc", "L2_cadre"), ("L2_bloc", "L3_cadre"),
            ("pcb_principal", "L2_bloc"), ("pcb_principal", "L3_cadre"), ("leds", "L2_bloc"), ("leds", "L1_bloc"),
            # facade et aimants
            ("facade", "L1_cadre"), ("facade", "diffuseur"), ("facade", "L1_bloc"), ("facade", "pastilles_facade"),
            ("pastilles_facade", "diffuseur"), ("pastilles_facade", "L1_cadre"),
            ("aimants", "L1_bloc"), ("aimants", "L2_bloc"), ("aimants", "diffuseur"),
            ("epoxy_aimants", "aimants"), ("epoxy_aimants", "L1_bloc"), ("epoxy_aimants", "L2_bloc"),
            # 16 vis (elles mordent dans L4 et dans le fond : couples non verifies)
            ("vis_bloc", "L1_bloc"), ("vis_bloc", "L2_bloc"), ("vis_bloc", "pcb_principal"), ("vis_bloc", "leds"),
            ("vis_bloc", "aimants"), ("vis_bloc", "L3_cadre"), ("vis_bloc", "diffuseur"),
            # plaque L4
            ("L4_corps", "fond"), ("L4_corps", "L3_cadre"), ("L4_corps", "pcb_principal"),
            # accroche murale (ecrou emmanche en force dans L4 : couple non verifie)
            ("ecrou_de_retenue", "pcb_principal"), ("ecrou_de_retenue", "fond"), ("vis_de_retenue", "fond"), ("vis_de_retenue", "L4_corps"),
            ("vis_de_retenue", "pcb_principal"), ("vis_de_retenue", "L2_bloc"), ("vis_de_retenue", "support_mural"),
            ("vis_murales", "support_mural"),
            # composants du dos
            ("cabochons", "boutons"), ("pile_rtc", "esp32_blindage"), ("usb_c", "support_mural"), ("cabochons", "support_mural"),
        ]
        pairs += [(name, "fond") for name in back_side]
        pairs += [("L4_corps", name) for name in back_side]
        pairs += [("ecrou_de_retenue", name) for name in back_side]
        bad = [f"piece inconnue : {n}" for n in sorted({n for pair in pairs for n in pair} - set(parts)) if n not in ("support_mural", "vis_murales")]
        for a, b_ in pairs:
            if a in parts and b_ in parts:
                v = _interference(parts[a].shape, parts[b_].shape)
                if not (v < 1e-3):
                    bad.append(f"{a} x {b_} = {v:.2f} mm3")
        add(not bad, "interferences entre pieces", f"{len(pairs)} couples verifies" if not bad else "; ".join(bad))
    return R


def report(results: list[Result]) -> tuple[str, bool]:
    ok = all(r.ok for r in results)
    lines = [str(r) for r in results]
    lines.append(f"--> {sum(r.ok for r in results)}/{len(results)} controles OK")
    return "\n".join(lines), ok
