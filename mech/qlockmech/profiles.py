"""Profils 2D de toutes les pieces plates, en repere "horloge".

Chaque fonction renvoie un ``Sketch`` build123d dont les coordonnees locales
(x, y) sont les coordonnees horloge (x a droite, y vers le BAS, vu de face).
Ces profils servent a la fois a l'extrusion 3D et a l'export DXF pour le laser.

Pieces decoupees :
  L1, L2 -> une couronne du cadre et un panneau du bloc lumiere, l'un dans l'autre
  L3     -> derniere couronne du cadre, en deux equerres emboitees : une dans la plaque de
            L1, l'autre dans celle de L2, autour des couronnes (voir ``sheet``)
  L4     -> cale de fond au format du bloc, evidee au droit des composants du dos de la
            carte, 16 avant-trous de vis a bois et le logement de l'ecrou M5 de l'accroche
  fond   -> plaque pleine collee, percee des seules interfaces arriere
"""

from __future__ import annotations

import math
import unicodedata
from functools import lru_cache

from build123d import (
    Align,
    Circle,
    Face,
    FontStyle,
    Kind,
    Plane,
    Polygon,
    Pos,
    Rectangle,
    RectangleRounded,
    RegularPolygon,
    Rot,
    Sketch,
    SlotOverall,
    Text,
    import_svg,
    mirror,
    offset,
)

from .design import REPO_ROOT, Box, Design, Point

MIN = (Align.MIN, Align.MIN)
CENTER = (Align.CENTER, Align.CENTER)

# rapport hauteur de capitale / corps de la police des reperes (Arial gras)
LABEL_FONT = "Arial"
LABEL_CAP_RATIO = 0.731


# --------------------------------------------------------------- utilitaires
def _circles(points, d: float) -> list:
    return [Pos(x, y) * Circle(d / 2) for x, y in points]


def _strip(a: Point, b: Point, w: float):
    """Bande rectangulaire de largeur ``w`` d'axe a -> b."""
    (ax, ay), (bx, by) = a, b
    length = math.hypot(bx - ax, by - ay)
    nx, ny = -(by - ay) / length * w / 2, (bx - ax) / length * w / 2
    # sommets en sens trigonometrique : la face garde sa normale +Z quel que
    # soit le sens a -> b (sinon l'union ne fusionne pas et l'extrusion s'inverse)
    return Polygon(
        (ax - nx, ay - ny), (bx - nx, by - ny), (bx + nx, by + ny), (ax + nx, ay + ny), align=None
    )


def _rounded_box(box: Box, r: float, grow: float = 0.0):
    """Rectangle a coins arrondis donne par (x0, y0, x1, y1), agrandi de ``grow``."""
    x0, y0, x1, y1 = box
    return Pos((x0 + x1) / 2, (y0 + y1) / 2) * RectangleRounded(x1 - x0 + 2 * grow, y1 - y0 + 2 * grow, r + grow)


def body_square(D: Design):
    """Contour exterieur du corps."""
    return Rectangle(D.size, D.size, align=MIN)


_square = body_square


# ------------------------------------------------------- bloc lumiere / cadre
def block_outline(D: Design, grow: float = 0.0):
    """Contour du bloc lumiere, agrandi de ``grow`` de chaque cote."""
    b = D.p.block
    return _rounded_box(D.block_rect, b.corner_r - b.clearance, grow)


def frame_opening(D: Design):
    """Ouverture du cadre = contour du bloc + jeu."""
    return block_outline(D, D.p.block.clearance)


def frame(D: Design) -> Sketch:
    """Couronne du cadre, identique pour L1 et L2 : aucun percage."""
    return _square(D) - frame_opening(D)


def half_joint(D: Design) -> float:
    """Abscisse du raccord des deux equerres de L3, sur le cote haut : la ou commence le conge de l'angle."""
    return D.size - D.p.body.frame_w - D.p.block.corner_r


def _tail(D: Design, grow: float = 0.0):
    """Queue d'aronde au bout du cote haut d'une equerre ; ``grow`` : jeu, pour son logement dans l'autre."""
    q, x, c = D.p.body.dovetail, half_joint(D), D.p.body.frame_w / 2
    a, b = q.neck / 2, q.head / 2
    tail = Polygon((x - 1, c - a), (x, c - a), (x + q.depth, c - b), (x + q.depth, c + b), (x, c + a), (x - 1, c + a), align=None)
    return offset(tail, amount=grow, kind=Kind.INTERSECTION) if grow else tail


def frame_halves(D: Design) -> tuple[Sketch, Sketch]:
    """Couronne L3 en deux equerres identiques, l'une tournee d'un demi-tour par rapport a l'autre.

    La premiere a le cote gauche entier, avec ses deux angles, et le cote haut jusqu'au raccord. Chacune finit par
    une queue d'aronde qui entre dans l'angle de l'autre. Les raccords tombent sur les chants haut et bas de
    l'horloge, ceux qu'on ne voit pas de cote.
    """
    s, x = D.size, half_joint(D)
    turn = Pos(s, s) * Rot(0, 0, 180)
    half = frame(D) & (Rectangle(s - x, s, align=MIN) + Rectangle(x, s - x, align=MIN))
    half = half + _tail(D) - turn * _tail(D, D.p.body.dovetail.play)
    return half, turn * half


def half_offset(D: Design) -> float:
    """Ecart entre une couronne et l'equerre qui l'entoure dans la plaque : le conge de l'equerre, puis la matiere laissee."""
    return D.p.block.corner_r + D.p.laser.gap


def sheet_size(D: Design) -> float:
    """Cote des plaques 1 et 2, sans marge."""
    return D.size + half_offset(D) + D.p.body.frame_w


def half_on_sheet(D: Design) -> Sketch:
    """Une equerre a sa place dans la plaque a decouper : autour de l'angle haut droit d'une couronne."""
    return Pos(sheet_size(D), D.size - sheet_size(D)) * Rot(0, 0, 90) * frame_halves(D)[0]


def sheet(D: Design, layer: str) -> list:
    """Contours de la plaque de 5 mm "L1" ou "L2" : l'exterieur de la couronne, le panneau du bloc, dont le bord est
    aussi l'ouverture de la couronne (un seul trait, qui fait le jeu), et une equerre de L3."""
    return [_square(D), {"L1": panel_L1, "L2": panel_L2}[layer](D, shared_contour=True), half_on_sheet(D)]


def _panel_base(D: Design, shared_contour: bool) -> Sketch:
    """Partie commune aux deux panneaux du bloc : puits et trous de passage des 16 vis.

    ``shared_contour`` : contour confondu avec l'ouverture du cadre (couronne et panneau
    coupes dans la meme plaque, le trait laser fait le jeu).
    """
    g = D.p.grid
    sk = frame_opening(D) if shared_contour else block_outline(D)
    sk -= _circles(D.cells, g.well_d)
    sk -= _circles(D.minute_positions.values(), D.p.minutes.well_d)
    sk -= _circles(D.block_screws, D.p.block.screw_clear_d)
    return sk


def panel_L1(D: Design, shared_contour: bool = False) -> Sketch:
    """Panneau avant du bloc : puits, trous des vis et des aimants.

    Les fraisures des 16 tetes de vis se font a la main (voir ``parts.panel_L1_solid``).
    """
    return _panel_base(D, shared_contour) - _circles(D.p.magnets.positions, D.p.magnets.hole_d)


def usb_leg_reliefs(D: Design) -> list:
    """Percages du panneau L2 en face des 4 pattes traversantes de l'USB-C.

    Les pattes s'arretent dans l'epaisseur de la carte, mais leur soudure peut former une goutte cote LED,
    juste sur la cloison entre deux puits : sans ces trous, le bloc porterait dessus. L1 les recouvre.
    """
    legs = [p for p, _ in D.usb_through_pads()[:len(D.USB_LEGS)]]
    return _circles(legs, D.p.interfaces.usb.leg_relief_d)


def panel_L2(D: Design, shared_contour: bool = False) -> Sketch:
    """Panneau arriere du bloc : puits, trous des vis, place des soudures de l'USB-C.

    Plein en face des aimants : il fait le fond de leurs trous.
    """
    return _panel_base(D, shared_contour) - usb_leg_reliefs(D)


# ---------------------------------------------------------------- plaque L4
def l4_pockets(D: Design, grow: float = 0.0) -> list:
    """Evidements rectangulaires de la plaque L4, agrandis de ``grow`` de chaque cote."""
    r = D.p.cavities.corner_r
    return [_rounded_box(box, r, grow) for _, box in D.pockets]


def battery_recess(D: Design):
    """Zone du fond creusee de l'interieur : tout l'evidement de la pile."""
    return _rounded_box(D.battery_pocket, D.p.cavities.corner_r)


def hexagon(af: float, at: Point = (0.0, 0.0), flat_down: bool = False):
    """Six pans de cote sur plats ``af``, deux plats verticaux, ou horizontaux si ``flat_down``."""
    rot = 0 if flat_down else 30
    return Pos(*at) * RegularPolygon(radius=af / 2 / math.cos(math.pi / 6), side_count=6, rotation=rot)


def hang_pocket(D: Design):
    """Logement de l'ecrou d'accroche dans la plaque L4 : le poids de l'horloge porte sur un plat."""
    h = D.p.interfaces.hang
    return hexagon(h.nut_pocket_af, (h.x, h.y), flat_down=True)


def plate_L4(D: Design) -> Sketch:
    """Cale de fond L4, au format du bloc (elle se loge dans le cadre) : evidements, avant-trous
    des 16 vis, logement de l'ecrou d'accroche."""
    sk = block_outline(D)
    sk -= l4_pockets(D)
    sk -= _circles(D.block_screws, D.p.block.screw_pilot_d)
    sk -= hang_pocket(D)
    return sk


def fit_test(D: Design) -> tuple[Sketch, list]:
    """Chute d'essai a couper avant L4 : (contour, trous et six pans, reperes graves).

    En haut, trois avant-trous a partir de ``screw_pilot_d``, pour verifier que la vis mord
    mieux dans le plus petit. En bas, des logements de l'ecrou M5 de 0.1 en 0.1 autour de
    ``nut_pocket_af`` : ils servent a regler la compensation du trait.
    """
    pilots = [round(D.p.block.screw_pilot_d + 0.5 * k, 2) for k in range(3)]
    hexes = [round(D.p.interfaces.hang.nut_pocket_af + 0.1 * k, 2) for k in range(-2, 3)]
    pitch, w, h = 16.0, 84.0, 48.0
    x0, y0 = 40.0, 40.0
    sk = Pos(x0, y0) * Rectangle(w, h, align=MIN)
    marks = []

    def row(sizes, y, cut):
        nonlocal sk
        for k, size in enumerate(sizes):
            x = x0 + w / 2 + pitch * (k - (len(sizes) - 1) / 2)
            sk -= cut(size, (x, y + 10.0))
            # vu de face, y vers le bas : le texte est retourne pour se lire a l'endroit dans le DXF
            text = Text(f"{size:.1f}", 3.0 / LABEL_CAP_RATIO, font=LABEL_FONT, font_style=FontStyle.BOLD, align=CENTER)
            marks.extend((Pos(x, y) * mirror(text, Plane.XZ)).faces())

    row(pilots, y0 + 6.0, lambda d, p: Pos(*p) * Circle(d / 2))
    row(hexes, y0 + 28.0, lambda af, p: hexagon(af, p, flat_down=True))
    return sk, marks


# ------------------------------------------------------------------- fond
def usb_slot(D: Design):
    u = D.p.interfaces.usb
    w, length = u.panel_slot
    rot = 90 if u.long_axis == "y" else 0
    return Pos(u.x, u.y) * SlotOverall(length, w, rotation=rot)


def service_points(D: Design) -> list[Point]:
    """Centres des poussoirs BOOT et RESET (= trous d'epingle du fond)."""
    s = D.p.interfaces.service
    return [tuple(s.boot), tuple(s.reset)]


def back_panel(D: Design) -> Sketch:
    """Fond colle : boutons, USB-C, capteur, vis d'accroche, BOOT / RESET."""
    i = D.p.interfaces
    sk = _square(D)
    sk -= _circles([(x, i.buttons.y) for x in i.buttons.x], i.buttons.hole_d)
    sk -= usb_slot(D)
    sk -= Pos(i.als.x, i.als.y) * Circle(i.als.hole_d / 2)
    sk -= Pos(i.hang.x, i.hang.y) * Circle(i.hang.panel_hole_d / 2)
    sk -= _circles(service_points(D), i.service.hole_d)
    return sk


def _sun(h: float) -> list:
    """Pictogramme "luminosite" : disque + 8 rayons, inscrit dans un cercle de diametre h."""
    out = [Circle(0.20 * h)]
    for k in range(8):
        a = math.radians(45 * k)
        c, s = math.cos(a), math.sin(a)
        out.append(_strip((0.31 * h * c, 0.31 * h * s), (0.50 * h * c, 0.50 * h * s), 0.10 * h))
    return out


def label_anchors(D: Design) -> list[Point]:
    """Centre du repere grave sous chaque bouton (repere horloge)."""
    b, bp = D.p.interfaces.buttons, D.p.back_panel
    return [(x, b.y + bp.label_dy) for x in b.x]


def service_label_anchors(D: Design) -> list[Point]:
    """Centre du repere grave sous chaque trou d'epingle (BOOT, RESET)."""
    dy = D.p.interfaces.service.label_dy
    return [(x, y + dy) for x, y in service_points(D)]


def back_labels(D: Design) -> list:
    """Reperes graves sur la face EXTERIEURE du fond : boutons, puis BOOT / RESET.

    Renvoyes en repere horloge (vu de face) : chaque glyphe est tourne de
    180 deg autour de son centre, il se lit donc a l'endroit quand on regarde
    le fond de l'arriere (x inverse, y inchange).
    """
    b, s, h = D.p.interfaces.buttons, D.p.interfaces.service, D.p.back_panel.label_h
    faces = []

    def engrave(anchor, shapes):
        for sh in shapes:
            faces.extend((Pos(*anchor) * Rot(0, 0, 180) * sh).faces())

    def text(label, height):
        return [Text(label, height / LABEL_CAP_RATIO, font=LABEL_FONT, font_style=FontStyle.BOLD, align=CENTER)]

    for anchor, label in zip(label_anchors(D), b.labels):
        engrave(anchor, _sun(h) if label == "soleil" else text(label, h))
    for anchor, label in zip(service_label_anchors(D), s.labels):
        engrave(anchor, text(label, s.label_h))
    return faces


# ------------------------------------------------------------------- PCB
def pcb_outline(D: Design, grow: float = 0.0):
    """Contour de la carte, agrandi de ``grow`` de chaque cote."""
    return _rounded_box(D.pcb_rect, D.p.pcb.main.corner_r, grow)


def antenna_cutout(D: Design):
    """Decoupe de la carte sous et autour de l'antenne de l'ESP32."""
    pm = D.p.pcb.main
    return _rounded_box(tuple(pm.antenna_cutout), pm.antenna_cutout_r)


def pcb_main(D: Design) -> Sketch:
    """Carte unique : 16 trous de vis, decoupe d'antenne."""
    pm = D.p.pcb.main
    sk = pcb_outline(D)
    sk -= _circles(D.block_screws, pm.screw_hole_d)
    sk -= antenna_cutout(D)
    return sk


# ---------------------------------------------------------------- facade
SHEET_CELL, SHEET_BASE = 30.0, 23.0         # planche des lettres : cote d'une case, ligne de base sous le haut de la case
SIGNS = {"'": "apostrophe", "’": "apostrophe", "-": "tiret", "\u0308": "trema"}     # nom des signes dans la planche


@lru_cache(maxsize=2)
def _signs(svg_path: str) -> dict[str, list[Face]]:
    """Contours de chaque signe de la planche, l'origine au milieu de sa case et sur la ligne de base."""
    out: dict[str, list[Face]] = {}
    for face in import_svg(svg_path, flip_y=False, align=None):
        c = face.bounding_box().center()
        to = Pos(-(c.X // SHEET_CELL + 0.5) * SHEET_CELL, -(c.Y // SHEET_CELL) * SHEET_CELL - SHEET_BASE)
        out.setdefault(face.label, []).append(to * face)
    return out


def names(text: str) -> list[str]:
    """Signes de la planche qui composent une case : la lettre d'abord, puis son accent ou l'apostrophe qui la suit."""
    return [SIGNS.get(q, q) for q in unicodedata.normalize("NFD", text)]


def facade_letters(D: Design, language: str = "") -> list[list[Face]]:
    """Lettres a decouper dans la facade d'une langue (par defaut celle qui est montree), VUES DE FACE : une liste de
    faces par case, dans l'ordre de ``Design.cells``."""
    f, g = D.p.facade, D.p.grid
    signs, (x0, x1), (y0, y1) = _signs(str(REPO_ROOT / f.letters)), f.letters_x, f.letters_y
    out = []
    for r, row in enumerate(D.languages[language or f.language]["letters"]):
        for c, text in enumerate(row):
            missing = [n for n in names(text) if n not in signs]
            if missing:
                raise ValueError(f"{f.letters} : il manque {missing} pour « {text} »")
            at = Pos(x0 + (x1 - x0) * c / (g.cols - 1), y0 + (y1 - y0) * r / (g.rows - 1))
            out.append([at * face for n in names(text) for face in signs[n]])
    return out


def facade_dots(D: Design) -> list:
    """Points des minutes a decouper dans la facade."""
    return _circles(D.minute_positions.values(), D.p.minutes.dot_d)


def facade(D: Design, language: str = "") -> Face:
    """Facade d'une langue : une plaque pleine ou les lettres et les points des minutes sont a jour."""
    holes = [face for faces in facade_letters(D, language) for face in faces] + [dot.face() for dot in facade_dots(D)]
    return Face(_square(D).face().outer_wire(), [face.outer_wire() for face in holes])


def diffuser(D: Design) -> Sketch:
    """Film diffusant colle sur la face avant du bloc : entier, il couvre les vis et les aimants."""
    return Sketch() + block_outline(D, -D.p.facade.diffuser_margin)


def facade_steel(D: Design) -> list:
    """Pastilles d'acier collees au dos de la facade, en face des aimants."""
    return _circles(D.p.magnets.positions, D.p.magnets.steel_d)
