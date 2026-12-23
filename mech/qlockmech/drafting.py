"""Outils de dessin technique : feuilles A3, vues a l'echelle, cotes.

Une ``Sheet`` est une feuille A3 paysage, en mm de papier, origine en bas a gauche. Une ``View`` y
pose de la geometrie build123d a une echelle donnee. Une cote n'est jamais tapee a la main : elle
ecrit la distance entre deux positions de la piece, et refuse de se dessiner si l'une d'elles n'est
pas sur la geometrie de la vue (sommet, centre ou bord de cercle, axe entre deux bords). Un plan ne
peut donc pas se decaler du modele sans que l'export echoue.
"""

from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path

from build123d import GeomType
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.collections import LineCollection
from matplotlib.figure import Figure
from matplotlib.font_manager import FontProperties
from matplotlib.lines import Line2D
from matplotlib.patches import Circle as Disc
from matplotlib.patches import PathPatch, Polygon
from matplotlib.path import Path as MPath
from matplotlib.textpath import text_to_path
from matplotlib.transforms import Bbox, TransformedBbox

W, H, M = 420.0, 297.0, 8.0                 # feuille A3 et marge du cadre
COL = 290.0                                 # colonne de droite : tableaux, notes, cartouche
TOP, BOTTOM, RIGHT = H - M, M, W - M

INK, DIM, SOFT, AXE = "#141414", "#0a4a94", "#6f6f6f", "#b0532a"
AXIS, HIDDEN, PHANTOM = (5.0, 1.0, 0.8, 1.0), (2.0, 1.0), (7.0, 1.0, 0.8, 1.0, 0.8, 1.0)   # traits, en mm
ARROW, CAP = 2.4, 2.4                       # fleche, hauteur des chiffres
# reglages matplotlib a poser (rc_context) autour de la construction des feuilles et de ``save``
RC = {"font.family": ["Arial", "DejaVu Sans"], "lines.scale_dashes": False, "pdf.fonttype": 42}
CAP_RATIO = 0.716                           # hauteur de capitale / corps (Arial)
TOL = 5e-3                                  # une cote doit tomber sur la geometrie a ce pres


def fmt(v: float, digits: int = 3) -> str:
    """Nombre a la francaise, sans zeros inutiles."""
    s = f"{v:.{digits}f}"
    return (s.rstrip("0").rstrip(".") if "." in s else s).replace(".", ",").replace("-", "\u2212")


def _pt(mm: float) -> float:
    return mm * 72.0 / 25.4


@lru_cache(maxsize=None)
def text_width(s: str, h: float = CAP, bold: bool = False) -> float:
    """Largeur d'un texte de capitales ``h`` mm, en mm."""
    font = FontProperties(family=RC["font.family"], weight="bold" if bold else "normal", size=100)
    return text_to_path.get_text_width_height_descent(s, font, False)[0] / 100 * h / CAP_RATIO


class Sheet:
    """Une feuille A3 : traits, textes, tableaux, cartouche."""

    def __init__(self, number: int, name: str, title: str, scale: str, view: str, matter: str = "", count: str = ""):
        self.number, self.name, self.title = number, name, title
        self.scale, self.view, self.matter, self.count = scale, view, matter, count
        self.boxes: list[tuple[float, float, float, float, str]] = []       # emprise des textes
        self.fig = Figure(figsize=(W / 25.4, H / 25.4))
        FigureCanvasAgg(self.fig)
        self.ax = self.fig.add_axes((0, 0, 1, 1))
        self.ax.set(xlim=(0, W), ylim=(0, H))
        self.ax.axis("off")

    # -------------------------------------------------------------- primitives
    def line(self, pts, w: float = 0.18, color: str = INK, dash=None, z: float = 3.0, clip=None):
        ln = Line2D(*zip(*pts), lw=_pt(w), color=color, zorder=z, solid_capstyle="butt",
                    ls=(0, tuple(_pt(d) for d in dash)) if dash else "-")
        self.ax.add_line(ln)
        if clip is not None:
            ln.set_clip_box(clip)

    def rect(self, x0, y0, x1, y1, w: float = 0.18, fill=None, color: str = INK, z: float = 1.0):
        self.ax.add_patch(Polygon([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], closed=True, lw=_pt(w) if w else 0,
                                  ec=color if w else "none", fc=fill or "none", zorder=z))

    def text(self, x, y, s, h: float = CAP, ha: str = "left", rot: float = 0.0, color: str = INK, bold: bool = False,
             box: bool = False, z: float = 6.0) -> float:
        """Texte pose sur sa ligne de base ; ``rot`` : 0 ou 90. Renvoie sa largeur."""
        w = text_width(s, h, bold)
        off = {"left": 0.0, "center": -w / 2, "right": -w}[ha]
        x0, y0, x1, y1 = (x + off, y, x + off + w, y + h) if not rot else (x - h, y + off, x, y + off + w)
        self.boxes.append((x0, y0, x1, y1, s))
        if box:
            self.rect(x0 - 0.6, y0 - 0.6, x1 + 0.6, y1 + 0.6, w=0, fill="white", z=z - 0.1)
        self.ax.text(x0 if not rot else x, y if not rot else y0, s, fontsize=_pt(h / CAP_RATIO), color=color, ha="left",
                     va="baseline", rotation=rot, rotation_mode="anchor", weight="bold" if bold else "normal", zorder=z)
        return w

    def notes(self, x, y, lines, h: float = 2.2, step: float = 4.0, title: str = "") -> float:
        """Paragraphe, une ligne par element ; renvoie l'ordonnee sous la derniere ligne."""
        if title:
            self.text(x, y, title, h + 0.3, bold=True)
            y -= step + 0.6
        for s in lines:
            self.text(x, y, s, h)
            y -= step
        return y

    def caption(self, x, y, s, sub: str = ""):
        """Titre d'une vue, centre."""
        self.text(x, y, s, 3.0, ha="center", bold=True)
        if sub:
            self.text(x, y - 4.2, sub, 2.2, ha="center", color=SOFT)

    def table(self, x, y, widths, rows, align: str = "", h: float = 2.1, step: float = 4.5) -> float:
        """Tableau dont la 1re ligne est l'en-tete, coin haut gauche en (x, y) ; renvoie l'ordonnee du bas."""
        align, x1 = align or "l" * len(widths), x + sum(widths)
        self.rect(x, y - step, x1, y, w=0, fill="#e6ebf2")
        for r, row in enumerate(rows):
            cx, base = x, y - (r + 1) * step + (step - h) / 2
            for wd, al, cell in zip(widths, align, row):
                at = {"l": cx + 1.2, "c": cx + wd / 2, "r": cx + wd - 1.2}[al]
                if text_width(str(cell), h, r == 0) > wd - 1.6:
                    raise ValueError(f"plan {self.name} : « {cell} » deborde de sa colonne")
                self.text(at, base, str(cell), h, ha={"l": "left", "c": "center", "r": "right"}[al], bold=r == 0)
                cx += wd
            self.line([(x, y - (r + 1) * step), (x1, y - (r + 1) * step)], 0.13, SOFT)
        bottom, cx = y - len(rows) * step, x
        self.line([(x, y), (x1, y)], 0.25)
        for wd in [0.0, *widths]:
            cx += wd
            self.line([(cx, y), (cx, bottom)], 0.13, SOFT)
        return bottom

    def bubble(self, x, y, s, r: float = 2.7):
        """Repere dans un cercle, centre en (x, y)."""
        self.ax.add_patch(Disc((x, y), r, fc="white", ec=DIM, lw=_pt(0.25), zorder=6))
        self.text(x, y - 1.15, s, 2.3, ha="center", color=DIM, bold=True, z=7)

    def wave(self, x, y0, y1):
        """Trait d'interruption : la piece continue au-dela."""
        n = 24
        self.line([(x + 0.7 * math.sin(4 * math.pi * k / n), y0 + (y1 - y0) * k / n) for k in range(n + 1)], 0.18, z=5)

    # --------------------------------------------------------------- cartouche
    def frame(self, project: str, revision: str, total: int):
        """Cadre de la feuille et cartouche, en bas a droite."""
        self.rect(M, BOTTOM, RIGHT, TOP, 0.5)
        x0, x1, y0 = COL, RIGHT, BOTTOM
        self.rect(x0, y0, x1, y0 + 42, 0.5, fill="white")
        for k in (10, 20, 30):
            self.line([(x0, y0 + k), (x1, y0 + k)], 0.25)
        self.text(x0 + 2, y0 + 37.8, project, 1.9, color=SOFT)
        size = min(3.6, 3.6 * 117.0 / text_width(self.title, 3.6, True))
        self.text(x0 + 2, y0 + 32.3, self.title, size, bold=True)
        rows = [[("Révision", revision), ("Plan", f"{self.number:02d} / {total:02d}"), ("Format", "A3, cotes en mm")],
                [("Échelle", self.scale), ("Vue", self.view)], [("Matière", self.matter or "—"), ("Quantité", self.count or "—")]]
        splits = [(0.0, 0.27, 0.55, 1.0), (0.0, 0.5, 1.0), (0.0, 0.72, 1.0)]
        for r, (row, cuts) in enumerate(zip(rows, splits)):
            for k, (label, value) in enumerate(row):
                x = x0 + cuts[k] * (x1 - x0)
                room = (cuts[k + 1] - cuts[k]) * (x1 - x0) - 4.5
                if k:
                    self.line([(x, y0 + 10 * r), (x, y0 + 10 * r + 10)], 0.25)
                self.text(x + 2, y0 + 10 * r + 6.9, label, 1.6, color=SOFT)
                size = min(2.5, 2.5 * room / text_width(value, 2.5))
                self.text(x + 2, y0 + 10 * r + 2.2, value, size)

    def clashes(self) -> list[tuple[str, str]]:
        """Textes qui se chevauchent, ou qui sortent du cadre."""
        out, e = [], 0.25
        for i, a in enumerate(self.boxes):
            if a[0] < M or a[1] < BOTTOM or a[2] > RIGHT or a[3] > TOP:
                out.append((a[4], "hors du cadre"))
            for b in self.boxes[i + 1:]:
                if a[0] < b[2] - e and b[0] < a[2] - e and a[1] < b[3] - e and b[1] < a[3] - e:
                    out.append((a[4], b[4]))
        return out


class View:
    """De la geometrie posee sur une feuille, avec ses cotes.

    ``u`` / ``v`` : axe du modele porte par l'horizontale / la verticale du papier, et son sens. Les
    profils sont en (X, Y) horloge : "+X" "-Y" vu de face, "-X" "-Y" vu de l'arriere. ``origin`` : point
    (a, b) de la piece pose en ``at`` ; ``window`` : partie dessinee (a0, a1, b0, b1).
    """

    def __init__(self, sheet: Sheet, at, scale: float, origin=(0.0, 0.0), u: str = "+X", v: str = "-Y", window=None):
        self.s, self.at, self.k, self.o = sheet, at, scale, origin
        self.ku, self.kv = (scale if u[0] == "+" else -scale), (scale if v[0] == "+" else -scale)
        self.au, self.av = u[1], v[1]
        self.a: set[float] = set()          # abscisses et ordonnees connues de la piece
        self.b: set[float] = set()
        self.rings: set[tuple[float, float, float]] = set()                 # cercles complets (a, b, d)
        self.arcs: dict[tuple[float, float, float], tuple[float, float]] = {}    # arcs (a, b, rayon) -> leur milieu
        self.clip = None
        if window:
            (x0, y0), (x1, y1) = self.P(window[0], window[2]), self.P(window[1], window[3])
            self.clip = TransformedBbox(Bbox([(min(x0, x1), min(y0, y1)), (max(x0, x1), max(y0, y1))]), sheet.ax.transData)

    def P(self, a: float, b: float) -> tuple[float, float]:
        """Position sur le papier du point (a, b) de la piece."""
        return self.at[0] + self.ku * (a - self.o[0]), self.at[1] + self.kv * (b - self.o[1])

    # --------------------------------------------------------------- geometrie
    def _ab(self, p) -> tuple[float, float]:
        return getattr(p, self.au), getattr(p, self.av)

    def _know(self, a, b):
        self.a.add(round(a, 4))
        self.b.add(round(b, 4))

    def _edge(self, e) -> list[tuple[float, float]]:
        """Points de la piece le long d'une arete ; retient au passage ses points remarquables."""
        kind, circle = e.geom_type, False
        if kind in (GeomType.CIRCLE, GeomType.ELLIPSE):             # un SVG peut decrire un cercle par une ellipse
            a, b = self._ab(e.arc_center)
            r, r1 = (math.dist(self._ab(e.position_at(t)), (a, b)) for t in (0.0, 0.25))
            circle = kind == GeomType.CIRCLE or abs(r - r1) < TOL
        if circle:
            if e.is_closed:
                self.rings.add((round(a, 4), round(b, 4), round(2 * r, 4)))
                self._know(a - r, b - r)
                self._know(a + r, b + r)
            else:
                self.arcs[(round(a, 4), round(b, 4), round(r, 4))] = self._ab(e.position_at(0.5))
            self._know(a, b)
            n = max(3, math.ceil(e.length / r / math.radians(4)))
        else:
            n = 1 if kind == GeomType.LINE else 10
        pts = [self._ab(p) for p in e.positions([k / n for k in range(n + 1)])]
        if not (circle and e.is_closed):
            self._know(*pts[0])
            self._know(*pts[-1])
        return pts

    def _loop(self, wire) -> list[tuple[float, float]]:
        """Contour ferme : les aretes mises bout a bout, chacune dans le bon sens."""
        todo = [self._edge(e) for e in wire.edges()]
        out = todo.pop(0)
        if todo and min(math.dist(out[0], q) for t in todo for q in (t[0], t[-1])) < \
                min(math.dist(out[-1], q) for t in todo for q in (t[0], t[-1])) - 1e-9:
            out.reverse()
        while todo:
            k = min(range(len(todo)), key=lambda j: min(math.dist(out[-1], todo[j][0]), math.dist(out[-1], todo[j][-1])))
            nxt = todo.pop(k)
            out += (nxt if math.dist(out[-1], nxt[0]) <= math.dist(out[-1], nxt[-1]) else nxt[::-1])[1:]
        return out

    def draw(self, shapes, fill=None, w: float = 0.35, color: str = INK, dash=None, hatch=None, z: float = 2.0):
        """Dessine les faces des formes ; ``hatch`` : (angle en degres, pas en mm de papier)."""
        for shape in shapes if isinstance(shapes, (list, tuple)) else [shapes]:
            for face in shape.faces():
                verts, codes = [], []
                for sign, wire in [(1, face.outer_wire())] + [(-1, q) for q in face.inner_wires()]:
                    pts = [self.P(*p) for p in self._loop(wire)]
                    area = sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(pts, pts[1:] + pts[:1]))
                    if area * sign < 0:                     # contour et trous en sens contraires : les trous restent vides
                        pts.reverse()
                    verts += [*pts, pts[0]]
                    codes += [MPath.MOVETO] + [MPath.LINETO] * (len(pts) - 1) + [MPath.CLOSEPOLY]
                patch = PathPatch(MPath(verts, codes), fc=fill or "none", ec=color if w else "none", lw=_pt(w), zorder=z,
                                  joinstyle="miter", ls=(0, tuple(_pt(d) for d in dash)) if dash else "-")
                self.s.ax.add_patch(patch)
                if self.clip is not None:
                    patch.set_clip_box(self.clip)
                if hatch:
                    self._hatch(patch, verts, *hatch, z + 0.1)

    def _hatch(self, patch, verts, angle: float, step: float, z: float):
        c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        along = [x * c + y * s for x, y in verts]
        across = [y * c - x * s for x, y in verts]
        lo, hi = min(along), max(along)
        k0, k1 = math.floor(min(across) / step), math.ceil(max(across) / step)
        segs = [[(t * c - k * step * s, t * s + k * step * c) for t in (lo, hi)] for k in range(k0, k1 + 1)]
        lines = LineCollection(segs, colors="#8a7352", linewidths=_pt(0.1), zorder=z)
        self.s.ax.add_collection(lines, autolim=False)
        lines.set_clip_path(patch)
        if self.clip is not None:
            lines.set_clip_box(self.clip)

    def box(self, a0, a1, b0, b1, fill=None, w: float = 0.35, color: str = INK, dash=None, z: float = 2.0):
        """Rectangle donne par ses bords (emprise d'un composant, d'une piece vue de profil)."""
        self._know(a0, b0)
        self._know(a1, b1)
        pts = [self.P(*p) for p in ((a0, b0), (a1, b0), (a1, b1), (a0, b1))]
        self.s.ax.add_patch(Polygon(pts, closed=True, fc=fill or "none", ec=color, lw=_pt(w), zorder=z,
                                    ls=(0, tuple(_pt(d) for d in dash)) if dash else "-"))

    def axis(self, a=None, b=None, lo: float = 0.0, hi: float = 0.0, dash=AXIS):
        """Trait d'axe vertical en ``a`` ou horizontal en ``b``, de ``lo`` a ``hi``. On peut ensuite coter
        depuis cet axe : il doit passer au milieu de deux bords de la vue."""
        known, c, ends = (self.a, a, [(a, lo), (a, hi)]) if b is None else (self.b, b, [(lo, b), (hi, b)])
        if not any(abs(2 * c - p - q) < TOL for p in known for q in known):
            raise ValueError(f"plan {self.s.name} : l'axe en {c:g} n'est au milieu de rien")
        known.add(round(c, 4))
        self.s.line([self.P(*p) for p in ends], 0.13, AXE, dash, z=2.6)

    # ------------------------------------------------------------------- cotes
    def _check(self, known: set[float], *values):
        for v in values:
            if not any(abs(v - k) < TOL for k in known):
                raise ValueError(f"plan {self.s.name} : rien dans la vue a la position {v:g}, la cote ne mesure rien")

    def _arrow(self, x, y, ux, uy):
        n, t = ARROW, 0.42
        self.s.ax.add_patch(Polygon([(x, y), (x - n * ux - t * uy, y - n * uy + t * ux), (x - n * ux + t * uy, y - n * uy - t * ux)],
                                    closed=True, fc=DIM, ec="none", zorder=5))

    def _dim(self, p, q, at: float, across: bool, label: str, side: int):
        """Cote entre deux points du papier ; ``across`` : horizontale. ``side`` met le texte au-dela d'un
        bout : 1 = a droite / en haut, -1 = a gauche / en bas ; 0 : au milieu s'il y tient, sinon 1."""
        i = 0 if across else 1
        if p[i] > q[i]:
            p, q = q, p
        pos = (lambda t, o=0.0: (t, at + o)) if across else (lambda t, o=0.0: (at + o, t))
        for r in (p, q):                                    # lignes d'attache
            d = at - r[1 - i]
            if abs(d) > 1.0:
                sg = math.copysign(1.0, d)
                a, b = r[1 - i] + 0.7 * sg, at + 1.1 * sg
                self.s.line([(r[0], a), (r[0], b)] if across else [(a, r[1]), (b, r[1])], 0.13, DIM, z=4)
        t0, t1 = p[i], q[i]
        length, wt = t1 - t0, text_width(label)
        inside, fits = length >= 2 * ARROW + 0.8, side == 0 and length >= wt + 1.0
        lo, hi = (t0, t1) if inside else (t0 - ARROW - 1.6, t1 + ARROW + 1.6)
        if fits:
            tc = (t0 + t1) / 2
        elif side >= 0:
            base = t1 if inside else hi
            tc, hi = base + 1.0 + wt / 2, base + 1.6 + wt
        else:
            base = t0 if inside else lo
            tc, lo = base - 1.0 - wt / 2, base - 1.6 - wt
        self.s.line([pos(lo), pos(hi)], 0.13, DIM, z=4)
        sg = 1 if inside else -1
        self._arrow(*pos(t0), *((-sg, 0) if across else (0, -sg)))
        self._arrow(*pos(t1), *((sg, 0) if across else (0, sg)))
        x, y = pos(tc, 0.8 if across else -0.8)
        self.s.text(x, y, label, ha="center", rot=0 if across else 90, color=DIM, box=True)

    def hdim(self, a0, a1, at: float, b=0.0, text: str = "{}", side: int = 0, digits: int = 3):
        """Cote horizontale entre deux abscisses de la piece, ligne de cote a l'ordonnee papier ``at``.
        ``b`` : ordonnee(s) d'ou partent les lignes d'attache."""
        self._check(self.a, a0, a1)
        b0, b1 = b if isinstance(b, tuple) else (b, b)
        self._dim(self.P(a0, b0), self.P(a1, b1), at, True, text.format(fmt(abs(a1 - a0), digits)), side)

    def vdim(self, b0, b1, at: float, a=0.0, text: str = "{}", side: int = 0, digits: int = 3):
        """Cote verticale entre deux ordonnees de la piece, ligne de cote a l'abscisse papier ``at``."""
        self._check(self.b, b0, b1)
        a0, a1 = a if isinstance(a, tuple) else (a, a)
        self._dim(self.P(a0, b0), self.P(a1, b1), at, False, text.format(fmt(abs(b1 - b0), digits)), side)

    def ladder(self, items, at: float, origin: float = 0.0, step: float = 4.0):
        """Ordonnees mesurees depuis ``origin``, en colonne a l'abscisse papier ``at``.
        ``items`` : (ordonnee, abscisse d'ou part la ligne d'attache)."""
        rows = sorted((self.P(a, b), abs(b - origin)) for b, a in items)
        rows.sort(key=lambda r: -r[0][1])
        self._check(self.b, *(b for b, _ in items))
        y = math.inf
        for (x0, y0), value in rows:
            y = min(y0, y - step)
            sg = 1 if at > x0 else -1
            self.s.line([(x0 + 0.7 * sg, y0), (at - 5 * sg, y0), (at - 1 * sg, y), (at, y)], 0.13, DIM, z=4)
            self.s.text(at + 0.8 * sg, y - CAP / 2, fmt(value), ha="left" if sg > 0 else "right", color=DIM)

    def count(self, d: float) -> int:
        """Nombre de cercles de diametre ``d`` dans la vue, meme entames par un trou voisin."""
        whole = {r[:2] for r in self.rings if abs(r[2] - d) < TOL}
        return len(whole | {q[:2] for q in self.arcs if abs(2 * q[2] - d) < TOL})

    def leader(self, a, b, to, *lines, r: float = 0.0, h: float = CAP):
        """Repere flechant le point (a, b), ou le cercle de rayon ``r`` autour de lui ; texte en ``to``."""
        (x0, y0), (x1, y1) = self.P(a, b), to
        n = math.hypot(x1 - x0, y1 - y0) or 1.0
        ux, uy = (x1 - x0) / n, (y1 - y0) / n
        tip = (x0 + ux * r * self.k, y0 + uy * r * self.k)
        self._arrow(*tip, -ux, -uy)
        sg = 1 if x1 >= x0 else -1
        self.s.line([(tip[0] + ux * ARROW * 0.8, tip[1] + uy * ARROW * 0.8), (x1, y1), (x1 + 2.5 * sg, y1)], 0.13, DIM, z=5)
        for k, s in enumerate(lines):
            self.s.text(x1 + 3.3 * sg, y1 - h / 2 - k * (h + 1.5), s, h, ha="left" if sg > 0 else "right", color=DIM, box=True)

    def dia(self, a, b, d: float, to, *more, text: str = "{}"):
        """Diametre du cercle (ou de l'arc) centre en (a, b) ; compte les cercles identiques : "16 × Ø3,4"."""
        if not any(math.dist(c[:2], (a, b)) < 4 * TOL and abs(c[2] - d) < TOL for c in [*self.rings, *((*q[:2], 2 * q[2]) for q in self.arcs)]):
            raise ValueError(f"plan {self.s.name} : pas de cercle d{d:g} en ({a:g}, {b:g})")
        n = self.count(d)
        self.leader(a, b, to, text.format((f"{n} × " if n > 1 else "") + f"Ø{fmt(d)}"), *more, r=d / 2)

    def radius(self, a, b, r: float, to, text: str = "R{}"):
        """Rayon de l'arc centre en (a, b), fleche au milieu de l'arc."""
        mid = next((m for q, m in self.arcs.items() if math.dist(q[:2], (a, b)) < TOL and abs(q[2] - r) < TOL), None)
        if mid is None:
            raise ValueError(f"plan {self.s.name} : pas d'arc R{r:g} en ({a:g}, {b:g})")
        self.leader(*mid, to, text.format(fmt(r)))


def save(sheets: list[Sheet], pdf: Path, project: str, revision: str) -> Path:
    """Toutes les feuilles dans un PDF A3, a l'echelle."""
    pdf.parent.mkdir(parents=True, exist_ok=True)
    with PdfPages(pdf, metadata={"Title": f"{project} rev {revision}", "CreationDate": None}) as book:
        for sh in sheets:
            sh.frame(project, revision, len(sheets))
            bad = sh.clashes()
            if bad:
                raise ValueError(f"plan {sh.name} : textes illisibles : {bad}")
            book.savefig(sh.fig)
    return pdf
