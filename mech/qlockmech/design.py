"""Chargement de ``common/design.toml`` et grandeurs derivees.

Tout le modele mecanique lit ses dimensions ici ; rien n'est code en dur
dans la geometrie.

Repere "horloge" (2D, vu de face) : x vers la droite, y vers le BAS, origine
au coin haut-gauche du corps. Profondeur ``d`` : 0 = face avant du corps,
negative vers l'arriere.

Architecture (ouverture par l'avant, carte unique prise en sandwich) :
  corps  = couronnes du cadre L1, L2, L3 collees sur un fond plein ; dans le cadre,
           collee sur le fond, la cale de fond L4, evidee au droit des composants du dos de
           la carte (l'ecrou M5 de l'accroche murale y est noye) ;
  bloc   = panneau L1 + panneau L2 colles (puits, aimants) ;
  carte  = une seule carte, posee sur L4 et serree par le bloc : 16 vis a bois a tete
           fraisee, mises par l'avant, se prennent dans L4 et finissent dans le fond.
Les niveaux se comptent depuis l'arriere (la carte repose sur L4, le bloc sur la
carte) : le bloc arrive donc en retrait du cadre, voir ``block_recess``.
"""

from __future__ import annotations

import math
import re
import tomllib
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from types import SimpleNamespace

REPO_ROOT = Path(__file__).resolve().parents[2]
DESIGN_FILE = REPO_ROOT / "common" / "design.toml"
LANGUAGES = REPO_ROOT / "common" / "langues"

Point = tuple[float, float]
Box = tuple[float, float, float, float]      # x0, y0, x1, y1

CORNERS = ("TL", "TR", "BR", "BL")
# Signe (sx, sy) du coin par rapport au centre du corps, y vers le bas.
CORNER_SIGN = {"TL": (-1, -1), "TR": (1, -1), "BR": (1, 1), "BL": (-1, 1)}


def _ns(obj):
    """dict imbrique -> SimpleNamespace (acces par attribut)."""
    if isinstance(obj, dict):
        return SimpleNamespace(**{k: _ns(v) for k, v in obj.items()})
    if isinstance(obj, list):
        return [_ns(v) for v in obj]
    return obj


@dataclass(frozen=True)
class Layer:
    id: str
    name: str
    t: float
    d_front: float  # profondeur de la face avant

    @property
    def d_back(self) -> float:
        return self.d_front - self.t


class Design:
    """Parametres de conception + geometrie derivee."""

    # Boitier des LED (WS2812B 5050) : cote du carre.
    LED_SIZE = 5.0

    def __init__(self, path: Path = DESIGN_FILE):
        self.path = Path(path)
        with open(self.path, "rb") as f:
            self.raw = tomllib.load(f)
        self.p = _ns(self.raw)

    # ------------------------------------------------------------------ corps
    @property
    def size(self) -> float:
        return self.p.body.size

    @cached_property
    def crowns(self) -> dict[str, Layer]:
        """Couronnes du cadre, de l'avant vers l'arriere : L1, L2, L3. Elles donnent l'epaisseur du corps."""
        out, d = {}, 0.0
        for lay in self.raw["body"]["layer"]:
            out[lay["id"]] = Layer(lay["id"], lay["name"], lay["t"], d)
            d -= lay["t"]
        return out

    @cached_property
    def layers(self) -> dict[str, Layer]:
        """Plaques du corps devant le fond : les couronnes, puis L4, logee dans le cadre.

        L4 et la derniere couronne sont collees sur le fond : leurs dos sont au meme niveau.
        """
        q = self.raw["body"]["plate"]
        d_back = -sum(lay.t for lay in self.crowns.values())
        return {**self.crowns, q["id"]: Layer(q["id"], q["name"], q["t"], d_back + q["t"])}

    @cached_property
    def panels(self) -> dict[str, Layer]:
        """Panneaux du bloc lumiere, de l'avant vers l'arriere : L1, L2. Ils reposent sur la carte."""
        items = self.raw["block"]["panel"]
        out, d = {}, self.d_pcb_front + sum(q["t"] for q in items)
        for q in items:
            out[q["id"]] = Layer(q["id"], q["name"], q["t"], round(d, 6))
            d -= q["t"]
        return out

    @property
    def body_t(self) -> float:
        """Epaisseur du corps : cadre + fond colle."""
        return sum(lay.t for lay in self.crowns.values()) + self.p.back_panel.t

    @property
    def block_t(self) -> float:
        """Epaisseur du bloc lumiere (panneaux L1 + L2)."""
        return sum(q.t for q in self.panels.values())

    # ------------------------------------------------------------- bloc lumiere
    @property
    def frame_rect(self) -> Box:
        """(x0, y0, x1, y1) de l'ouverture du cadre."""
        w, s = self.p.body.frame_w, self.size
        return (w, w, s - w, s - w)

    @property
    def block_rect(self) -> Box:
        """(x0, y0, x1, y1) du bloc lumiere (ouverture du cadre moins le jeu)."""
        x0, y0, x1, y1 = self.frame_rect
        c = self.p.block.clearance
        return (x0 + c, y0 + c, x1 - c, y1 - c)

    @cached_property
    def block_screws(self) -> list[Point]:
        """Les 16 vis : elles traversent le bloc et la carte et se prennent dans la plaque L4."""
        return [tuple(p) for p in self.p.block.screws]

    def _in_grid(self, p: Point) -> bool:
        g = self.p.grid
        return g.x_first < p[0] < g.x_last and g.y_first < p[1] < g.y_last

    @property
    def inner_screws(self) -> list[Point]:
        """Vis placees entre les puits (dans l'emprise de la grille)."""
        return [p for p in self.block_screws if self._in_grid(p)]

    @property
    def rim_screws(self) -> list[Point]:
        """Vis du pourtour (angles et milieux des cotes)."""
        return [p for p in self.block_screws if not self._in_grid(p)]

    @property
    def head_recess(self) -> float:
        """Retrait du dessus de la tete de vis sous la face avant du bloc (tete et fraisure a 90 deg)."""
        return (self.p.block.screw_sink_d - self.p.block.screw_head_d) / 2

    @property
    def tip_in_back(self) -> float:
        """Longueur de pointe plantee dans le fond (la longueur d'une vis fraisee comprend sa tete)."""
        return round(self.head_recess + self.p.block.screw_len - (self.d_block_front - self.d_panel_in), 6)

    @property
    def back_left(self) -> float:
        """Bois restant entre la pointe des vis et la face exterieure du fond."""
        return round(self.p.back_panel.t - self.tip_in_back, 6)

    def screw_d_at(self, from_tip: float) -> float:
        """Diametre exterieur du filet a une distance donnee du bout de la vis (pointe conique)."""
        return self.p.block.screw_d * min(1.0, max(0.0, from_tip) / self.p.block.screw_tip)

    # ------------------------------------------------------- niveaux (profondeur)
    @property
    def d_panel_in(self) -> float:
        """Face interieure du fond = face arriere de L4."""
        return self.layers["L4"].d_back

    @property
    def d_panel_out(self) -> float:
        return self.d_panel_in - self.p.back_panel.t

    @property
    def d_pcb_back(self) -> float:
        """Dos du PCB = face avant de la plaque L4 : la carte est posee dessus."""
        return self.layers["L4"].d_front

    @property
    def d_pcb_front(self) -> float:
        """Face avant (LED) du PCB = face arriere du bloc."""
        return round(self.d_pcb_back + self.p.pcb.main.t, 6)

    @property
    def d_block_front(self) -> float:
        """Face avant du bloc lumiere."""
        return self.panels["L1"].d_front

    @property
    def d_block_back(self) -> float:
        """Face arriere du bloc = face LED du PCB (le bloc est pose sur la carte)."""
        return self.d_pcb_front

    @property
    def block_recess(self) -> float:
        """Retrait de la face avant du bloc par rapport au cadre."""
        return round(-self.d_block_front, 6)

    @property
    def d_film_front(self) -> float:
        """Face avant du film diffusant, colle sur le bloc."""
        return round(self.d_block_front + self.p.facade.diffuser_t, 6)

    @property
    def d_facade_back(self) -> float:
        """Dos de la facade : elle se pose sur ses pastilles d'acier, elles-memes sur le film (ou, si elles
        sont plus minces que la place disponible, sur le cadre)."""
        m = self.p.magnets
        return round(max(0.0, self.d_film_front + m.steel_t + m.steel_glue_t), 6)

    @property
    def film_gap(self) -> float:
        """Jeu entre le film diffusant et le dos de la facade."""
        return round(self.d_facade_back - self.d_film_front, 6)

    @property
    def d_magnet_front(self) -> float:
        """Face avant des aimants : au ras du bloc, juste derriere le film."""
        return self.d_block_front

    @property
    def magnet_glue_t(self) -> float:
        """Epaisseur d'epoxy entre l'aimant et le panneau L2, qui fait le fond du trou."""
        return round(self.panels["L1"].t - self.p.magnets.t, 6)

    @property
    def back_gap(self) -> float:
        """Distance entre le dos du PCB et le fond = epaisseur de la plaque L4."""
        return self.d_pcb_back - self.d_panel_in

    @property
    def panel_out_height(self) -> float:
        """Face exterieure du fond, mesuree depuis le dos du PCB."""
        return self.d_pcb_back - self.d_panel_out

    # -------------------------------------------------------- evidements de L4
    @cached_property
    def pockets(self) -> list[tuple[str, Box]]:
        """(nom, (x0, y0, x1, y1)) des evidements rectangulaires de la plaque L4.

        Ceux de ``design.toml`` plus un carre autour de chaque bouton (collerette
        du cabochon). Les avant-trous des vis et le logement de l'ecrou sont a part.
        """
        cv, b = self.p.cavities, self.p.interfaces.buttons
        out = [(q.name, tuple(q.box)) for q in cv.boxes]
        h = cv.button / 2
        out += [(f"bouton {lab}", (x - h, b.y - h, x + h, b.y + h)) for x, lab in zip(b.x, b.labels)]
        return out

    @cached_property
    def battery_pocket(self) -> Box:
        """Evidement de la pile : la face interieure du fond y est creusee (clip plus haut que L4)."""
        bat = self.p.interfaces.battery
        return next(box for _, box in self.pockets if box[0] < bat.x < box[2] and box[1] < bat.y < box[3])

    # ------------------------------------------------------------------ grille
    @property
    def pitch_x(self) -> float:
        g = self.p.grid
        return (g.x_last - g.x_first) / (g.cols - 1)

    @property
    def pitch_y(self) -> float:
        g = self.p.grid
        return (g.y_last - g.y_first) / (g.rows - 1)

    def cell(self, col: int, row: int) -> Point:
        g = self.p.grid
        return (g.x_first + col * self.pitch_x, g.y_first + row * self.pitch_y)

    def col_x(self, col: float) -> float:
        """Abscisse d'une colonne ; ``col`` demi-entier = entre deux colonnes."""
        return self.p.grid.x_first + col * self.pitch_x

    def row_y(self, row: float) -> float:
        return self.p.grid.y_first + row * self.pitch_y

    @cached_property
    def cells(self) -> list[Point]:
        g = self.p.grid
        return [self.cell(c, r) for r in range(g.rows) for c in range(g.cols)]

    @cached_property
    def languages(self) -> dict[str, dict]:
        """Langues de common/langues, celle de la facade montree d'abord : code -> contenu du fichier, ou chaque
        rangee de ``letters`` est une liste de cases. L'apostrophe partage celle de la lettre qu'elle suit (O'CLOCK)."""
        files = sorted(LANGUAGES.glob("*.toml"), key=lambda p: (p.stem != self.p.facade.language, p.stem))
        out = {p.stem: tomllib.loads(p.read_text(encoding="utf-8")) for p in files}
        return {code: {**q, "letters": [re.findall(r".['’]?", row) for row in q["letters"]]} for code, q in out.items()}

    # ---------------------------------------------------------------- minutes
    def minute_pos(self, corner: str) -> Point:
        sx, sy = CORNER_SIGN[corner]
        m, s = self.p.minutes.inset, self.size
        return (m if sx < 0 else s - m, m if sy < 0 else s - m)

    @cached_property
    def minute_positions(self) -> dict[str, Point]:
        return {c: self.minute_pos(c) for c in CORNERS}

    # ------------------------------------------------------------ chaine de LED
    @cached_property
    def led_chain(self) -> list[dict]:
        """Ordre electrique des LED : matrice en serpentin puis minutes.

        Chaque entree : index, ref ("D1"...), kind ("letter"/"minute"),
        x, y, et col/row ou corner.
        """
        g = self.p.grid
        ltr0 = self.p.leds.matrix_first_row_dir == "LTR"
        chain = []
        for r in range(g.rows):
            ltr = ltr0 if r % 2 == 0 else not ltr0
            cols = range(g.cols) if ltr else range(g.cols - 1, -1, -1)
            for c in cols:
                x, y = self.cell(c, r)
                chain.append(dict(kind="letter", col=c, row=r, x=x, y=y, ltr=ltr))
        for corner in self.p.leds.minutes_chain:
            x, y = self.minute_pos(corner)
            chain.append(dict(kind="minute", corner=corner, x=x, y=y))
        for i, led in enumerate(chain):
            led["index"] = i
            led["ref"] = f"D{i + 1}"
        return chain

    # -------------------------------------------------------------------- PCB
    @property
    def pcb_rect(self) -> Box:
        """(x0, y0, x1, y1) de la carte."""
        m = self.p.pcb.main
        return (m.x, m.y, m.x + m.w, m.y + m.h)

    # ------------------------------------------------------------------ ESP32
    @property
    def esp_rect(self) -> Box:
        """(x0, y0, x1, y1) du module ESP32, antenne vers le bas."""
        e = self.p.interfaces.esp
        w, length, _ = e.body
        return (e.x - w / 2, e.y_antenna_end - length, e.x + w / 2, e.y_antenna_end)

    @property
    def esp_antenna_y(self) -> float:
        """Debut de la zone d'antenne du module (elle finit a ``y_antenna_end``)."""
        e = self.p.interfaces.esp
        return e.y_antenna_end - e.antenna_len

    # ----------------------------------------------------------------- USB-C
    # Empreinte SHOU HAN TYPE-C 16PLT-H6.5 : 4 pattes de blindage traversantes et
    # 2 pions de centrage, positions relatives au centre pour un grand axe selon x.
    USB_LEGS = ((-2.4, -2.15), (2.4, -2.15), (-2.4, 2.15), (2.4, 2.15))
    USB_PEGS = ((-3.75, 0.0), (3.75, 0.0))
    USB_LEG_PAD = (1.35, 1.1)        # pastille d'une patte (le long du grand axe, en travers)
    USB_PEG_PAD_D = 1.1
    # longueur des pattes sous le plan de pose (modele 3D du fabricant : 7.35 hors tout pour 6.5)
    USB_LEG_LEN = 0.85

    def usb_through_pads(self) -> list[tuple[Point, float]]:
        """(centre, rayon d'encombrement) des pattes et pions traversants de l'USB-C."""
        u = self.p.interfaces.usb
        swap = u.long_axis == "y"
        out = []
        r_leg = math.hypot(self.USB_LEG_PAD[0], self.USB_LEG_PAD[1]) / 2
        for (dx, dy), r in [(q, r_leg) for q in self.USB_LEGS] + [(q, self.USB_PEG_PAD_D / 2) for q in self.USB_PEGS]:
            if swap:
                dx, dy = dy, dx
            out.append(((u.x + dx, u.y + dy), r))
        return out

    # -------------------------------------------------------------- cabochons
    @cached_property
    def cap(self) -> SimpleNamespace:
        """Cotes d'un cabochon de bouton, hauteurs mesurees depuis le dos du PCB."""
        b = self.p.interfaces.buttons
        z_top = self.panel_out_height + b.cap_proud          # face visible
        z_seat = b.height                                    # appui sur le poussoir
        fl_top = self.back_gap - b.flange_gap                # collerette, bouton relache
        fl_bot = fl_top - b.flange_t
        cav_top = b.body[2] + b.travel + b.skirt_clear       # plafond de la jupe
        return SimpleNamespace(
            z_top=z_top, z_seat=z_seat, fl_top=fl_top, fl_bot=fl_bot, cav_top=cav_top,
            roof=z_top - z_seat, height=z_top - fl_bot,
        )

    # ------------------------------------------------------- accroche murale
    @cached_property
    def hang(self) -> SimpleNamespace:
        """Cotes de l'ecrou et de la vis d'accroche, hauteurs z depuis le dos du PCB (z croit vers le mur).

        L'ecrou est au fond de son logement de la plaque L4, contre le fond de
        l'horloge : c'est la que la vis le tire quand l'horloge bascule.
        """
        h, wb = self.p.interfaces.hang, self.p.wall_bracket
        nut_z1 = self.back_gap
        nut_z0 = nut_z1 - h.nut_t
        z_head = self.panel_out_height + wb.keyhole_plate_t + h.head_play    # dessous de la tete
        z_tip = z_head - h.screw_len
        return SimpleNamespace(nut_z0=nut_z0, nut_z1=nut_z1, z_head=z_head, z_tip=z_tip,
                               engaged=nut_z1 - max(nut_z0, z_tip))

    # ---------------------------------------------------------------- resume
    def summary(self) -> str:
        b = self.p.block
        lines = [f"{self.p.meta.name} rev {self.p.meta.revision}"]
        lines.append(f"corps {self.size:g} x {self.size:g} x {self.body_t:g} mm (+ facade {self.p.facade.t:g})")
        for lay in self.layers.values():
            lines.append(f"  {lay.id}  {lay.t:>4g} mm  d = {lay.d_front:>6.2f} .. {lay.d_back:>6.2f}   {lay.name}")
        bp = self.p.back_panel
        lines.append(f"  fond {bp.t:>3g} mm  d = {self.d_panel_in:>6.2f} .. {self.d_panel_out:>6.2f}   fond plein, colle")
        x0, y0, x1, y1 = self.block_rect
        lines.append(f"bloc lumiere {x1 - x0:g} x {y1 - y0:g} x {self.block_t:g} mm, cadre de {self.p.body.frame_w:g} mm, "
                     f"jeu {b.clearance:g} mm")
        for q in self.panels.values():
            lines.append(f"  {q.id}  {q.t:>4g} mm  d = {q.d_front:>6.2f} .. {q.d_back:>6.2f}   {q.name}")
        lines.append(f"  bloc en retrait de {self.block_recess:.2f} mm du cadre, film de {self.p.facade.diffuser_t:g} ; "
                     f"facade a {self.d_facade_back:.2f} mm du cadre")
        pm = self.p.pcb.main
        lines.append(f"carte {pm.w:g} x {pm.h:g} x {pm.t:g} : face LED d = {self.d_pcb_front:.2f}, dos d = {self.d_pcb_back:.2f}")
        m = self.p.magnets
        lines.append(f"{len(m.positions)} aimants d{m.d:g} x {m.t:g} derriere le film : d = {self.d_magnet_front:.2f} .. "
                     f"{self.d_magnet_front - m.t:.2f}, sur {self.magnet_glue_t:.1f} mm d'epoxy")
        lines.append(f"{len(self.block_screws)} vis a bois {b.screw_d:g} x {b.screw_len:g} a tete fraisee ({len(self.rim_screws)} au pourtour, "
                     f"{len(self.inner_screws)} entre les puits), pointe de {self.tip_in_back:.1f} mm dans le fond")
        lines.append(f"derriere la carte : plaque L4 de {self.back_gap:.2f} mm, {len(self.pockets)} evidements")
        lines.append(f"face exterieure du fond a {self.panel_out_height:.2f} mm du dos de la carte")
        lines.append(f"pas grille : {self.pitch_x:.3f} x {self.pitch_y:.3f} mm, {len(self.led_chain)} LED")
        return "\n".join(lines)


if __name__ == "__main__":
    print(Design().summary())
