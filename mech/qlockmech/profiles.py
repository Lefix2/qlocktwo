"""Profils 2D de toutes les pieces plates, en repere "horloge".

Chaque fonction renvoie un ``Sketch`` build123d dont les coordonnees locales
(x, y) sont les coordonnees horloge (x a droite, y vers le BAS, vu de face).
Ces profils servent a la fois a l'extrusion 3D et a l'export DXF pour le laser.

Pieces decoupees :
  L1, L2 -> une couronne du cadre et un panneau du bloc lumiere, l'un dans l'autre
  L3     -> derniere couronne du cadre, en deux equerres : une dans la plaque de L1,
            l'autre dans celle de L2, autour des couronnes (voir ``sheet``)
  L4     -> cale de fond au format du bloc, evidee au droit des composants du dos de la
            carte, 16 avant-trous de vis a bois et le logement de l'ecrou M5 de l'accroche
  fond   -> plaque pleine collee, percee des seules interfaces arriere
"""

from __future__ import annotations

import math
from functools import lru_cache

from build123d import (
    Align,
    Circle,
    Face,
    FontStyle,
    Plane,
    Polygon,
    Polyline,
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


def _half(D: Design) -> Sketch:
    """Equerre de la couronne L3 : le cote gauche entier et le cote haut jusqu'au cote droit."""
    s, w = D.size, D.p.body.frame_w
    return Rectangle(w, s, align=MIN) + Rectangle(s - w, w, align=MIN)


def frame_halves(D: Design) -> tuple[Sketch, Sketch]:
    """Couronne L3 en deux equerres identiques, l'une tournee d'un demi-tour par rapport a l'autre.

    Leurs angles interieurs sont vifs (caches derriere le bloc). Les deux joints tombent sur les
    chants haut et bas de l'horloge, ceux qu'on ne voit pas de cote.
    """
    return _half(D), Pos(D.size, D.size) * Rot(0, 0, 180) * _half(D)


def half_on_sheet(D: Design) -> Sketch:
    """La meme equerre a sa place dans la plaque a decouper : contre l'angle haut droit d'une couronne."""
    s, w = D.size, D.p.body.frame_w
    return Pos(s + w, -w) * Rot(0, 0, 90) * _half(D)


def sheet(D: Design, layer: str, kerf: float = 0.0) -> tuple[list, list]:
    """Plaque de 5 mm "L1" ou "L2" : couronne, panneau du bloc et une equerre de L3.

    Deux pieces voisines partagent leur trait de coupe, dessine une seule fois. Renvoie
    (contours fermes, lignes ouvertes) : le contour exterieur de l'ensemble couronne + equerre,
    le panneau (son bord est l'ouverture de la couronne : le trait fait le jeu), puis la ligne
    qui separe la couronne de l'equerre. ``kerf`` ne decale ici que cette ligne, du cote de
    l'equerre ; l'export compense les contours fermes.
    """
    s, w, k = D.size, D.p.body.frame_w, kerf / 2
    panel = {"L1": panel_L1, "L2": panel_L2}[layer]
    line = Polyline((w - k, -k), (s + k, -k), (s + k, s - 2 * w + k))
    return [_square(D) + half_on_sheet(D), panel(D, shared_contour=True)], [line]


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


def panel_L2(D: Design, shared_contour: bool = False) -> Sketch:
    """Panneau arriere du bloc : puits et trous des vis, rien d'autre.

    Plein en face des aimants : il fait le fond de leurs trous.
    """
    return _panel_base(D, shared_contour)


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
@lru_cache(maxsize=2)
def _facade_wires(svg_path: str, size: float):
    """Contours bruts du SVG de facade, tries par role (lettres, points)."""
    letters, dots = [], []
    for w in import_svg(svg_path, flip_y=False, align=None):
        bb = w.bounding_box()
        if bb.size.X > size * 0.9:  # cadre exterieur
            continue
        is_dot = abs(bb.size.X - bb.size.Y) < 0.05 and bb.size.X < 5
        (dots if is_dot else letters).append(w)
    return letters, dots


def facade_openings(D: Design) -> tuple[list, list]:
    """(lettres, points minutes) sous forme de faces, VUES DE FACE.

    Le SVG source est en miroir (gravure par l'arriere) : on le retourne ici.
    """
    f = D.p.facade
    letters, dots = _facade_wires(str(REPO_ROOT / f.svg), D.size)

    def to_face(w):
        face = Face(w)
        if f.svg_is_mirrored:
            face = Pos(D.size, 0) * mirror(face, Plane.YZ)
        return face

    return [to_face(w) for w in letters], [to_face(w) for w in dots]


def facade(D: Design) -> Sketch:
    """Facade ajouree (pour le rendu ; en realite la peinture est gravee)."""
    letters, dots = facade_openings(D)
    return _square(D) - letters - dots


def diffuser(D: Design) -> Sketch:
    """Film diffusant colle sur la face avant du bloc : entier, il couvre les vis et les aimants."""
    return Sketch() + block_outline(D, -D.p.facade.diffuser_margin)


def facade_steel(D: Design) -> list:
    """Pastilles d'acier collees au dos de la facade, en face des aimants."""
    return _circles(D.p.magnets.positions, D.p.magnets.steel_d)
