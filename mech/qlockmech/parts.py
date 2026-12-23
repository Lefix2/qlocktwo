"""Pieces 3D et assemblage, dans le repere du modele Fusion v1.

Repere monde : X = x horloge (droite), Z = y horloge (bas), Y = profondeur
(0 = face avant du corps, + vers la facade, - vers le mur). Un STEP exporte
d'ici se superpose donc directement au design ``QLockTwo_v1``.

Convention de construction : chaque piece est dessinee dans le plan local
(x, y horloge) puis extrudee "vers l'arriere" depuis sa face avant.

Groupes de pieces (``Part.group``) :
  facade   facade, pastilles d'acier collees au dos
  block    bloc lumiere : panneaux L1 + L2, aimants, film diffusant
  pcb      la carte et ses composants (posee sur la plaque L4, serree par le bloc)
  body     corps colle : couronnes L1 / L2 / L3, plaque evidee L4, fond
  hardware vis du bloc, cabochons, ecrou et vis de retenue
  bracket  support mural et ses 4 vis
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
from build123d import (
    Align,
    CenterOf,
    Circle,
    Color,
    Compound,
    Cone,
    Cylinder,
    Location,
    Plane,
    Pos,
    Rectangle,
    Rot,
    SlotOverall,
    Solid,
    Vector,
    extrude,
)

from . import profiles
from .design import Design

MIN2 = (Align.MIN, Align.MIN)
ZMIN = (Align.CENTER, Align.CENTER, Align.MIN)

# couleurs (r, g, b)
C_MDF = (0.80, 0.64, 0.45)          # bloc lumiere
C_MDF_BODY = (0.68, 0.52, 0.36)     # corps
C_MDF_BACK = (0.62, 0.47, 0.32)     # fond
C_MDF_L4 = (0.74, 0.58, 0.40)       # plaque evidee L4
C_LACQUER = (0.95, 0.95, 0.94)      # laque blanche des faces exterieures
C_FACADE = (0.04, 0.04, 0.05)
C_PCB = (0.05, 0.33, 0.20)
C_LED = (0.96, 0.96, 0.92)
C_METAL = (0.72, 0.73, 0.75)
C_BLACK = (0.12, 0.12, 0.13)
C_SHIELD = (0.80, 0.80, 0.78)
C_BRASS = (0.78, 0.62, 0.25)
C_BRACKET = (0.90, 0.90, 0.88)
C_FILM = (0.97, 0.97, 0.95)
C_PRINT = (0.09, 0.09, 0.10)        # pieces imprimees (noir)
C_BURNT = (0.25, 0.17, 0.10)        # gravure laser dans le MDF
C_EPOXY = (0.90, 0.72, 0.30)

# masses volumiques (g/cm3) pour l'estimation de masse
RHO_MDF = 0.75
RHO_FR4 = 1.85
RHO_PMMA = 1.19
RHO_ALU = 2.70
RHO_FILM = 1.20                     # film diffusant (polyester / polycarbonate)
RHO_PRINT = 1.15                    # PLA / PETG imprime, remplissage dense
RHO_STEEL = 7.85
RHO_MAGNET = 7.5                    # neodyme
RHO_EPOXY = 1.15
RHO_PARTS = 2.5                     # composants electroniques (ordre de grandeur)

# XKB TS-1187A (BOOT / RESET) : emprise du boitier, la hauteur vient de design.toml
SERVICE_SWITCH_SIZE = 5.1
# pile bouton CR1220 : diametre, epaisseur
CR1220 = (12.5, 2.0)
# capot du clip MY-1220-03 (modele 3D du fabricant) : largeur, profondeur, tole, decalage en y
CLIP_TOP = (13.6, 12.0, 0.25, -0.9)


@dataclass
class Part:
    name: str
    shape: object                    # Solid / Part / Compound build123d, en repere monde
    color: tuple[float, float, float]
    group: str                       # facade | block | pcb | body | hardware | bracket
    desc: str = ""
    explode: float = 0.0             # decalage en profondeur pour la vue eclatee
    density: float = 0.0             # g/cm3 (0 = sans masse : reperes graves)
    lacquer: Callable | None = None  # (coins mini, coins maxi, tolerance) de facettes, en mm -> lesquelles sont laquees
    meta: dict = field(default_factory=dict)


def at_depth(d_front: float) -> Location:
    """Local (x, y, z) -> monde (x, d_front - z, y)."""
    return Plane(origin=(0, d_front, 0), x_dir=(1, 0, 0), z_dir=(0, -1, 0)).location


def slab(sketch, d_front: float, t: float):
    """Extrude un profil horloge vers l'arriere depuis la profondeur d_front."""
    return at_depth(d_front) * extrude(sketch, amount=t)


def _group(shapes, label: str):
    return Compound(children=list(shapes), label=label)


# ---------------------------------------------------------- composants PCB
def _back(D: Design, sketch, z0: float, z1: float):
    """Volume pose au DOS du PCB, entre les hauteurs z0 et z1 (z croit vers le mur)."""
    return at_depth(D.d_pcb_back - z0) * extrude(sketch, amount=z1 - z0)


def _on_back(D: Design, solid):
    """Solide construit en (x, y horloge, z = hauteur au-dessus du dos du PCB) -> monde."""
    return at_depth(D.d_pcb_back) * solid


def _front(D: Design, sketch, height: float):
    """Volume pose sur la face LED du PCB."""
    return at_depth(D.d_pcb_front + height) * extrude(sketch, amount=height)


def leds(D: Design):
    h = D.p.leds.height
    body = Rectangle(D.LED_SIZE, D.LED_SIZE)
    return _group([_front(D, Pos(led["x"], led["y"]) * body, h) for led in D.led_chain], "LED")


def buttons(D: Design):
    b = D.p.interfaces.buttons
    out = []
    for x in b.x:
        out.append(_back(D, Pos(x, b.y) * Rectangle(b.body[0], b.body[1]), 0, b.body[2]))
        out.append(_back(D, Pos(x, b.y) * Circle(b.plunger_d / 2), b.body[2], b.height))
    return _group(out, "boutons")


def cap_solid(D: Design):
    """Cabochon de bouton : axe z = axe du bouton, z = hauteur au-dessus du dos du PCB.

    Disque visible (chanfreine), collerette retenue derriere le fond, jupe qui
    degage le corps du poussoir, logement qui repose sur le poussoir.
    """
    b, c = D.p.interfaces.buttons, D.cap
    ch, eps = b.cap_chamfer, 0.1
    solid = Pos(0, 0, c.fl_bot) * Cylinder(b.cap_d / 2, c.z_top - ch - c.fl_bot, align=ZMIN)
    solid += Pos(0, 0, c.z_top - ch) * Cone(b.cap_d / 2, b.cap_d / 2 - ch, ch, align=ZMIN)
    solid += Pos(0, 0, c.fl_bot) * Cylinder(b.flange_d / 2, b.flange_t, align=ZMIN)
    solid -= Pos(0, 0, c.fl_bot - eps) * Cylinder(b.skirt_inner_d / 2, c.cav_top - c.fl_bot + eps, align=ZMIN)
    solid -= Pos(0, 0, c.fl_bot - eps) * Cylinder(b.socket_d / 2, c.z_seat - c.fl_bot + eps, align=ZMIN)
    return solid


def cap_print(D: Design):
    """Cabochon en position d'impression : collerette contre le plateau (z = 0)."""
    return Pos(0, 0, -D.cap.fl_bot) * cap_solid(D)


def caps(D: Design):
    b = D.p.interfaces.buttons
    one = cap_solid(D)
    return _group([_on_back(D, Pos(x, b.y, 0) * one) for x in b.x], "cabochons")


def usb_c(D: Design):
    u = D.p.interfaces.usb
    thick, width = u.body
    rot = 90 if u.long_axis == "y" else 0
    shell = Pos(u.x, u.y) * SlotOverall(width, thick, rotation=rot)
    base = Pos(u.x, u.y) * Rot(0, 0, rot) * Rectangle(width, thick + 1.4)
    return _group([_back(D, base, 0, 1.0), _back(D, shell, 1.0, u.height)], "USB-C")


def als(D: Design):
    a = D.p.interfaces.als
    return _back(D, Pos(a.x, a.y) * Rectangle(a.body[0], a.body[1]), 0, a.body[2])


def battery(D: Design):
    """Clip CR1220 : pattes au ras du PCB, pile, capot plat au-dessus de toute la pile et ses deux flancs."""
    b = D.p.interfaces.battery
    w, _, h = b.body
    tw, td, tt, dy = CLIP_TOP
    yc = b.y + dy
    legs = Pos(b.x, b.y) * Rectangle(w, 4.3)
    cell = Pos(b.x, yc) * Circle(CR1220[0] / 2)
    top = Pos(b.x, yc) * Rectangle(tw, td)
    out = [_back(D, legs, 0, 0.25), _back(D, cell, 0.25, 0.25 + CR1220[1]), _back(D, top, h - tt, h)]
    out += [_back(D, Pos(b.x + sx * (tw - tt) / 2, yc) * Rectangle(tt, td), 0.25, h - tt) for sx in (-1, 1)]
    return _group(out, "pile")


def esp_module(D: Design):
    """ESP32-S3-MINI-1 : circuit (dont la zone d'antenne, vers le bas) et blindage."""
    e = D.p.interfaces.esp
    w, length, h = e.body
    _, y0, _, y1 = D.esp_rect
    can_len = length - e.antenna_len
    board = _back(D, Pos(e.x, (y0 + y1) / 2) * Rectangle(w, length), 0, 0.8)
    can = _back(D, Pos(e.x, y0 + can_len / 2) * Rectangle(w - 1.0, can_len - 1.0), 0.8, h)
    return board, can


def service_switches(D: Design):
    """Poussoirs BOOT et RESET, atteints par un trou d'epingle du fond."""
    s = D.p.interfaces.service
    sq = Rectangle(SERVICE_SWITCH_SIZE, SERVICE_SWITCH_SIZE)
    return _group([_back(D, Pos(*p) * sq, 0, s.switch_h) for p in profiles.service_points(D)], "BOOT / RESET")


# ------------------------------------------------------------- bloc lumiere
def panel_L1_solid(D: Design):
    """Panneau avant du bloc avec ses 16 fraisures a 90 deg (faites a la main apres la decoupe)."""
    b, q = D.p.block, D.panels["L1"]
    r0, r1 = b.screw_sink_d / 2, b.screw_clear_d / 2
    eps = 0.1                                   # le cone depasse un peu devant la face
    sink = Pos(0, 0, -eps) * Cone(r0 + eps, r1, r0 - r1 + eps, align=ZMIN)
    return slab(profiles.panel_L1(D), q.d_front, q.t) - [at_depth(q.d_front) * (Pos(x, y, 0) * sink) for x, y in D.block_screws]


def block_screws(D: Design):
    """16 vis a bois a tete fraisee : la tete est noyee dans le panneau L1, la tige traverse le bloc et
    la carte, le filet se prend dans la plaque L4 et la pointe finit dans le fond."""
    b = D.p.block
    r, rh, z0 = b.screw_d / 2, b.screw_head_d / 2, D.head_recess
    # z local = profondeur sous la face avant du bloc
    one = Pos(0, 0, z0) * Cone(rh, rh - b.screw_head_h, b.screw_head_h, align=ZMIN)
    one += Pos(0, 0, z0 + rh - r) * Cylinder(r, b.screw_len - b.screw_tip - (rh - r), align=ZMIN)
    one += Pos(0, 0, z0 + b.screw_len - b.screw_tip) * Cone(r, 0, b.screw_tip, align=ZMIN)
    return _group([at_depth(D.d_block_front) * (Pos(x, y, 0) * one) for x, y in D.block_screws], "vis du bloc")


# ------------------------------------------------------ fond et accroche murale
def back_panel_solid(D: Design):
    """Fond : plaque pleine, creusee de l'interieur sous le clip de pile (plus haut que L4)."""
    bat = D.p.interfaces.battery
    solid = slab(profiles.back_panel(D), D.d_panel_in, D.p.back_panel.t)
    eps = 0.1
    return solid - slab(profiles.battery_recess(D), D.d_panel_in + eps, bat.fond_recess + eps)


def hang_nut(D: Design):
    """Ecrou M5 bas de l'accroche murale, au fond de son logement de L4 : il s'appuie sur le fond."""
    h, k = D.p.interfaces.hang, D.hang
    nut = profiles.hexagon(h.nut_af, (h.x, h.y), flat_down=True) - Pos(h.x, h.y) * Circle(h.screw_d / 2)
    return _back(D, nut, k.nut_z0, k.nut_z1)


def retaining_screw(D: Design):
    """Vis d'accroche mise par l'arriere : tete derriere la plaque du trou de serrure, filetage
    dans l'ecrou de la plaque L4, bout juste derriere la carte."""
    h, k = D.p.interfaces.hang, D.hang
    shank = Pos(h.x, h.y) * Circle(h.screw_d / 2)
    head = Pos(h.x, h.y) * Circle(h.head_d / 2)
    return _group([_back(D, shank, k.z_tip, k.z_head), _back(D, head, k.z_head, k.z_head + h.head_h)], "vis de retenue")


# -------------------------------------------------------------- quincaillerie
def magnets(D: Design, d: float | None = None):
    """Aimants dans les trous du panneau L1, au ras de sa face avant : le film passe devant."""
    m = D.p.magnets
    disc = Circle((d or m.d) / 2)
    return _group([slab(Pos(x, y) * disc, D.d_magnet_front, m.t) for x, y in m.positions], "aimants")


def magnet_glue(D: Design):
    """Epoxy au fond des trous d'aimants, contre le panneau L2."""
    m = D.p.magnets
    disc = Circle(m.hole_d / 2)
    return _group([slab(Pos(x, y) * disc, D.d_magnet_front - m.t, D.magnet_glue_t) for x, y in m.positions], "epoxy")


def facade_steel(D: Design):
    """Pastilles d'acier collees au dos de la facade, posees sur le film en face des aimants."""
    m = D.p.magnets
    return _group([slab(disc, D.d_film_front + m.steel_t, m.steel_t) for disc in profiles.facade_steel(D)], "pastilles de facade")


def back_labels(D: Design, t: float = 0.03):
    """Reperes graves (boutons, BOOT / RESET) : pellicule sur la face exterieure du fond."""
    return _group([slab(face, D.d_panel_out, t) for face in profiles.back_labels(D)], "reperes")


# ------------------------------------------------------------ support mural
def wall_bracket_solid(D: Design):
    """Support mural 240 x 240 x 20 (geometrie du 'WallFix' v1, sans conges).

    Repere local : (x, y horloge), z = 0 sur la face contre l'horloge, z = t cote mur.
    """
    wb, h = D.p.wall_bracket, D.p.interfaces.hang
    x, y, s, t, mw = wb.x, wb.y, wb.size, wb.t, wb.member_w
    frame = Pos(x, y) * Rectangle(s, s, align=MIN2) - Pos(x + mw, y + mw) * Rectangle(s - 2 * mw, s - 2 * mw, align=MIN2)
    solid = extrude(frame, amount=t)

    def cut(sk, z0, z1):
        return Pos(0, 0, z0) * extrude(sk, amount=z1 - z0)

    # allegements en face avant (montants haut et bas)
    for xa, xb in wb.recess_x:
        for ya in (y, y + s - mw):
            solid -= cut(Pos(xa, ya) * Rectangle(xb - xa, mw, align=MIN2), 0, wb.recess_depth)
    # trou de serrure : entree au-dessus, fente vers le bas jusqu'au point d'accroche
    ye = h.y + wb.keyhole_entry_dy
    key = Pos(h.x, ye) * Circle(wb.keyhole_entry_d / 2)
    key += Pos(h.x, h.y) * Circle(wb.keyhole_slot_d / 2)
    key += Pos(h.x, (ye + h.y) / 2) * Rectangle(wb.keyhole_slot_d, abs(h.y - ye))
    solid -= cut(key, 0, wb.keyhole_plate_t)
    # logement de la tete de vis, debouchant cote mur
    solid -= cut(Pos(h.x, y + mw / 2) * Rectangle(wb.head_cavity, wb.head_cavity), wb.keyhole_plate_t, t)
    # passage de cable dans le montant bas
    solid -= cut(Pos(h.x - wb.conduit_w / 2, y + s - mw) * Rectangle(wb.conduit_w, mw, align=MIN2), 0, wb.conduit_depth)
    # 4 vis murales, tete noyee cote horloge
    k = wb.wall_screw_inset
    for px in (x + k, x + s - k):
        for py in (y + k, y + s - k):
            solid -= cut(Pos(px, py) * Circle(wb.wall_screw_d / 2), 0, t)
            solid -= cut(Pos(px, py) * Circle(wb.wall_screw_cbore_d / 2), 0, wb.wall_screw_cbore_depth)
    return solid


def wall_bracket(D: Design):
    """Support mural en place, contre le fond."""
    return at_depth(D.d_panel_out) * wall_bracket_solid(D)


def wall_screws(D: Design):
    """Les 4 vis du support, tete au fond de son logement, coupees au ras du mur."""
    wb = D.p.wall_bracket
    k, d, head_h = wb.wall_screw_inset, wb.wall_screw_d - 0.4, 2.5
    at = [(wb.x + a, wb.y + b) for a in (k, wb.size - k) for b in (k, wb.size - k)]
    z = D.d_panel_out - wb.wall_screw_cbore_depth                   # fond du logement
    return _group([s for x, y in at for s in (slab(Pos(x, y) * Circle(wb.wall_screw_cbore_d / 2 - 0.3), z + head_h, head_h),
                                              slab(Pos(x, y) * Circle(d / 2), z, wb.t - wb.wall_screw_cbore_depth))], "vis murales")


def wall_bracket_print(D: Design):
    """Support en position d'impression : face cote mur contre le plateau, centree.

    Les allegements, le trou de serrure et le passage de cable s'ouvrent vers
    le haut ; seul le plafond du logement de tete de vis est un pont.
    """
    wb = D.p.wall_bracket
    c = wb.size / 2
    return Pos(-(wb.x + c), wb.y + c, wb.t) * (Rot(180, 0, 0) * wall_bracket_solid(D))


# ------------------------------------------------------------------ assemblage
# decalages de la vue eclatee (de l'avant vers l'arriere). Le corps est montre ouvert : couronnes, ecrou
# de l'accroche, plaque L4, cabochons, fond. Les aimants et l'ecrou sortent du cote ou ils entrent, devant.
X_FACADE, X_FILM, X_SCREWS, X_MAGNETS, X_BLOCK, X_PCB = 172, 156, 146, 136, 128, 104
X_FRAME, X_NUT, X_L4, X_CAPS, X_FOND = 66, 54, 40, 14, 0
X_HANG, X_BRACKET = -34, -64


def build(D: Design, with_bracket: bool = True) -> dict[str, Part]:
    """Construit toutes les pieces positionnees. Cle = nom de piece."""
    L, Q, f, bp = D.layers, D.panels, D.p.facade, D.p.back_panel
    pm, blk, hg, mag = D.p.pcb.main, D.p.block, D.p.interfaces.hang, D.p.magnets
    n_screws = len(D.block_screws)
    parts: dict[str, Part] = {}

    def add(name, shape, color, group, desc="", explode=0.0, density=0.0, lacquer=None, **meta):
        shape.label = name
        shape.color = Color(*color)
        parts[name] = Part(name, shape, color, group, desc, explode, density, lacquer, meta)

    # Laque : les chants et le dos de l'horloge, le devant du cadre et du bloc, les parois des puits. Le reste du
    # MDF est brut.
    at = np.array([(*p, D.p.grid.well_d / 2) for p in D.cells] + [(*p, D.p.minutes.well_d / 2) for p in D.minute_positions.values()])
    rim = lambda lo, hi, e: (hi[..., 0] < e) | (lo[..., 0] > D.size - e) | (hi[..., 2] < e) | (lo[..., 2] > D.size - e)
    front = lambda d: lambda lo, hi, e: lo[..., 1] > d - e
    back = lambda lo, hi, e: hi[..., 1] < D.d_panel_out + e
    wells = lambda lo, hi, e: (hi[..., 1] - lo[..., 1] > e) & (
        np.hypot((lo + hi)[..., None, 0] / 2 - at[:, 0], (lo + hi)[..., None, 2] / 2 - at[:, 1]) < at[:, 2] + e).any(-1)
    both = lambda a, b: lambda *face: a(*face) | b(*face)

    # ------------------------------------------------------------- facade
    add("facade", at_depth(D.d_facade_back + f.t) * Solid.extrude(profiles.facade(D), Vector(0, 0, f.t)), C_FACADE, "facade",
        f"PMMA noir {f.t:g} mm, lettres et points des minutes decoupes au travers", explode=X_FACADE, density=RHO_PMMA)
    add("pastilles_facade", facade_steel(D), C_METAL, "facade",
        f"{len(mag.positions)} pastilles d'acier d{mag.steel_d:g} x {mag.steel_t:g} collees au dos de la facade",
        explode=X_FACADE - 6, density=RHO_STEEL)

    # -------------------------------------------------------- bloc lumiere
    add("diffuseur", slab(profiles.diffuser(D), D.d_film_front, f.diffuser_t), C_FILM, "block",
        f"film diffusant {f.diffuser_t:g} mm entier, colle sur le bloc par-dessus les vis et les aimants", explode=X_FILM, density=RHO_FILM)
    add("L1_bloc", panel_L1_solid(D), C_MDF, "block",
        f"panneau avant du bloc, MDF {Q['L1'].t:g} mm, {n_screws} fraisures a la main", explode=X_BLOCK, density=RHO_MDF,
        lacquer=both(front(Q["L1"].d_front), wells), laser=True)
    add("L2_bloc", slab(profiles.panel_L2(D), Q["L2"].d_front, Q["L2"].t), C_MDF, "block",
        f"panneau arriere du bloc, MDF {Q['L2'].t:g} mm", explode=X_BLOCK, density=RHO_MDF, lacquer=wells, laser=True)
    add("aimants", magnets(D), C_METAL, "block",
        f"{len(mag.positions)} aimants d{mag.d:g} x {mag.t:g}", explode=X_MAGNETS, density=RHO_MAGNET)
    add("epoxy_aimants", magnet_glue(D), C_EPOXY, "block",
        f"{D.magnet_glue_t:g} mm d'epoxy derriere chaque aimant", explode=X_BLOCK, density=RHO_EPOXY)

    # ---------------------------------------------------- carte et composants
    add("pcb_principal", slab(profiles.pcb_main(D), D.d_pcb_front, pm.t), C_PCB, "pcb",
        f"carte unique FR4 {pm.w:g} x {pm.h:g} x {pm.t:g}, posee sur la plaque L4 et serree par le bloc",
        explode=X_PCB, density=RHO_FR4)
    add("leds", leds(D), C_LED, "pcb", f"{len(D.led_chain)} x {D.p.leds.type}", explode=X_PCB, density=RHO_PARTS)
    esp_board, esp_can = esp_module(D)
    add("esp32_carte", esp_board, C_BLACK, "pcb", "ESP32-S3-MINI-1 (circuit + antenne)", explode=X_PCB, density=RHO_PARTS)
    add("esp32_blindage", esp_can, C_SHIELD, "pcb", "ESP32-S3-MINI-1 (blindage)", explode=X_PCB, density=RHO_PARTS)
    add("usb_c", usb_c(D), C_METAL, "pcb", "USB-C vertical 16 broches", explode=X_PCB, density=RHO_PARTS)
    b = D.p.interfaces.buttons
    add("boutons", buttons(D), C_SHIELD, "pcb", f"4 poussoirs {b.body[0]:g} x {b.body[1]:g} x {b.height:g}",
        explode=X_PCB, density=RHO_PARTS)
    add("poussoirs_service", service_switches(D), C_SHIELD, "pcb", "poussoirs BOOT et RESET", explode=X_PCB, density=RHO_PARTS)
    add("capteur_lumiere", als(D), C_BLACK, "pcb", "VEML7700", explode=X_PCB, density=RHO_PARTS)
    add("pile_rtc", battery(D), C_METAL, "pcb", "pile CR1220 + clip (sauvegarde RTC)", explode=X_PCB, density=RHO_PARTS)

    # --------------------------------------------------------- corps colle
    for lay in ("L1", "L2"):
        add(f"{lay}_cadre", slab(profiles.frame(D), L[lay].d_front, L[lay].t), C_MDF_BODY, "body",
            f"couronne du cadre, MDF {L[lay].t:g} mm", explode=X_FRAME, density=RHO_MDF,
            lacquer=both(rim, front(L["L1"].d_front)), laser=True)
    add("L3_cadre", _group([slab(half, L["L3"].d_front, L["L3"].t) for half in profiles.frame_halves(D)], "L3"), C_MDF_BODY, "body",
        f"couronne arriere du cadre en deux equerres emboitees, MDF {L['L3'].t:g} mm", explode=X_FRAME, density=RHO_MDF, lacquer=rim, laser=True)
    add("L4_corps", slab(profiles.plate_L4(D), L["L4"].d_front, L["L4"].t), C_MDF_L4, "body",
        f"cale de fond dans le cadre, MDF {L['L4'].t:g} mm, evidee au droit des composants du dos de la carte",
        explode=X_L4, density=RHO_MDF, laser=True)
    add("fond", back_panel_solid(D), C_MDF_BACK, "body",
        f"fond plein colle, MDF {bp.t:g} mm", explode=X_FOND, density=RHO_MDF, lacquer=both(rim, back), laser=True)
    add("reperes_fond", back_labels(D), C_BURNT, "body",
        "reperes graves sur la face exterieure du fond (boutons, BOOT / RESET)", explode=X_FOND)
    # -------------------------------------------------------- quincaillerie
    add("vis_bloc", block_screws(D), C_METAL, "hardware",
        f"{n_screws} vis a bois {blk.screw_d:g} x {blk.screw_len:g} a tete fraisee", explode=X_SCREWS, density=RHO_STEEL)
    add("cabochons", caps(D), C_PRINT, "hardware",
        f"4 cabochons imprimes d{b.cap_d:g}, collerette d{b.flange_d:g}", explode=X_CAPS, density=RHO_PRINT, printed=True)
    add("ecrou_de_retenue", hang_nut(D), C_BRASS, "hardware",
        f"ecrou M{hg.screw_d:g} bas emmanche dans la plaque L4, en appui sur le fond", explode=X_NUT, density=RHO_STEEL)
    add("vis_de_retenue", retaining_screw(D), C_METAL, "hardware",
        f"vis M{hg.screw_d:g} x {hg.screw_len:g} (accroche dans le trou de serrure)", explode=X_HANG, density=RHO_STEEL)
    if with_bracket:
        add("support_mural", wall_bracket(D), C_BRACKET, "bracket",
            f"{D.p.wall_bracket.size:g} x {D.p.wall_bracket.size:g} x {D.p.wall_bracket.t:g}",
            explode=X_BRACKET, density=RHO_PRINT, printed=True)
        add("vis_murales", wall_screws(D), C_METAL, "bracket", "4 vis murales", explode=X_BRACKET, density=RHO_STEEL)
    return parts


def assembly(parts: dict[str, Part], label: str = "QLOCKTWO") -> Compound:
    return Compound(children=[p.shape for p in parts.values()], label=label)


# ---------------------------------------------------------------------- masse
def mass_report(parts: dict[str, Part], skip_groups: tuple[str, ...] = ("bracket",)):
    """Masse estimee de ce qui est suspendu a la vis de retenue (tout sauf le support mural).

    Renvoie (lignes, total_g, centre) : lignes = (nom, volume cm3, masse g),
    centre = (x, y horloge, profondeur d) du centre de gravite.
    Hors estimation : cuivre, soudure et petits composants de la carte, colle.
    """
    rows, total, mx, my, md = [], 0.0, 0.0, 0.0, 0.0
    for p in parts.values():
        if p.group in skip_groups or not p.density:
            continue
        solids = p.shape.solids()
        vol = sum(s.volume for s in solids)
        grams = vol / 1000.0 * p.density
        for s in solids:
            c, w = s.center(CenterOf.MASS), s.volume / 1000.0 * p.density
            mx, my, md = mx + c.X * w, my + c.Z * w, md + c.Y * w
        rows.append((p.name, vol / 1000.0, grams))
        total += grams
    return rows, total, (mx / total, my / total, md / total)


def mass_text(D: Design, parts: dict[str, Part]) -> str:
    rows, total, (cx, cy, cd) = mass_report(parts)
    by_group: dict[str, float] = {}
    for name, _, grams in rows:
        by_group[parts[name].group] = by_group.get(parts[name].group, 0.0) + grams
    label = {"facade": "facade", "block": "bloc lumiere", "pcb": "carte nue + composants modelises",
             "body": "corps (cadre, L4, fond)", "hardware": "vis, ecrou, cabochons"}
    lines = ["masse estimee de l'horloge (sans le support mural) :"]
    lines += [f"  {label.get(g, g):<36s} {m:7.0f} g" for g, m in by_group.items()]
    lines.append(f"  {'total':<36s} {total:7.0f} g   (hors cuivre, soudure, petits composants et colle)")
    lines.append(f"  centre de gravite : x = {cx:.1f}, y = {cy:.1f}, d = {cd:.1f} mm "
                 f"(soit {cd - D.d_panel_out:.1f} mm devant la face exterieure du fond)")
    return "\n".join(lines)
