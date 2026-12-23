"""Outils de mise en page hors-ligne (lecture seule) pour les cartes du projet.

Charge un instantane JSON de la carte (board_dump.py), applique un plan de
placement / routage decrit en Python (main_layout.py), verifie isolements et
connexite, simule le remplissage des plans de cuivre et dessine des vues de
controle. Aucun fichier KiCad n'est ecrit : le plan est ensuite applique dans
KiCad (outils Konnect), puis valide par le DRC.

La simulation de remplissage (Board.fill) reprend les etapes de KiCad :
degagement autour du cuivre des autres nets, freins thermiques (anneau + 4
rayons testes un par un), suppression des languettes plus fines que la largeur
minimale, puis suppression des ilots sans pastille. Elle sert a savoir, avant
de toucher a la carte, si un plan de masse reste d'un seul tenant.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass

from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import polygonize, unary_union
from shapely.strtree import STRtree

CLR = 0.2          # isolement cuivre/cuivre vise (classe de net par defaut)
HOLE_CLR = 0.25    # isolement trou/cuivre
EDGE_CLR = 0.5
EPS = 0.001
ZONE_MARGIN = 0.0005                # marge que KiCad ajoute aux degagements des zones (mesuree)
ZC_NONE, ZC_THERMAL, ZC_FULL, ZC_THT_THERMAL = 0, 1, 2, 3
PAD_PTH = 0


def _k(p):
    return (round(p[0], 3), round(p[1], 3))


def rot(q, deg):
    """Rotation KiCad (angle positif = anti-horaire a l'ecran, y vers le bas)."""
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return (q[0] * c + q[1] * s, -q[0] * s + q[1] * c)


def rect_poly(cx, cy, w, h, deg):
    pts = [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]
    return Polygon([(cx + rot(p, deg)[0], cy + rot(p, deg)[1]) for p in pts])


def stadium(cx, cy, w, h, deg, res=12):
    """Oblong w x h (cercle si w == h)."""
    r = min(w, h) / 2
    half = (max(w, h) - min(w, h)) / 2
    if half < 1e-6:
        return Point(cx, cy).buffer(r, res)
    a, b = ((-half, 0), (half, 0)) if w > h else ((0, -half), (0, half))
    a, b = rot(a, deg), rot(b, deg)
    return LineString([(cx + a[0], cy + a[1]), (cx + b[0], cy + b[1])]).buffer(r, res)


def pad_shape(px, py, w, h, deg, shape, rr=0.25, res=12):
    """Cuivre d'une pastille : 0 cercle, 1 rectangle, 2 oblong, 4 rectangle arrondi."""
    if shape == 0:
        return Point(px, py).buffer(max(w, h) / 2, res)
    if shape == 2:
        return stadium(px, py, w, h, deg, res)
    if shape == 4 and rr > 0:
        r = rr * min(w, h)
        return rect_poly(px, py, w - 2 * r, h - 2 * r, deg).buffer(r, max(4, res // 2))
    return rect_poly(px, py, w, h, deg)


def arc_points(d, n=24):
    """Points d'un arc KiCad (depart, milieu, arrivee, centre)."""
    cx, cy = d['cx'], d['cy']
    a0 = math.atan2(d['y1'] - cy, d['x1'] - cx)
    a1 = math.atan2(d['y2'] - cy, d['x2'] - cx)
    am = math.atan2(d['my'] - cy, d['mx'] - cx)
    r = math.hypot(d['x1'] - cx, d['y1'] - cy)
    d1 = (a1 - a0) % (2 * math.pi)
    if (am - a0) % (2 * math.pi) > d1:      # le milieu n'est pas sur l'arc direct : sens inverse
        d1 -= 2 * math.pi
    pts = [(cx + r * math.cos(a0 + d1 * k / n), cy + r * math.sin(a0 + d1 * k / n)) for k in range(n + 1)]
    pts[0], pts[-1] = (d['x1'], d['y1']), (d['x2'], d['y2'])
    return pts


def polys_of(g):
    """Liste des polygones d'une geometrie shapely quelconque."""
    if g.is_empty:
        return []
    if isinstance(g, Polygon):
        return [g]
    return [p for p in getattr(g, 'geoms', []) if isinstance(p, Polygon) and not p.is_empty]


def opening(g, r, res=4):
    """Supprime les languettes plus fines que 2 r (erosion puis dilatation)."""
    if r <= EPS:
        return g
    return g.buffer(-r, res).buffer(r, res)


@dataclass
class Item:
    kind: str            # pad / track / via / zone
    net: str
    layers: tuple        # ('F.Cu',), ('B.Cu',) ou les deux
    geom: object
    ref: str = ''
    num: str = ''
    drill: float = 0.0
    hole: object = None
    planned: bool = False
    x: float = 0.0
    y: float = 0.0
    w: float = 0.0
    pad: dict = None     # donnees brutes de la pastille (forme, raccordement aux zones)
    prot: float = 0.0    # orientation prevue de la pastille
    x2: float = 0.0      # extremite d'une piste
    y2: float = 0.0


def _tkey(net, layer, x1, y1, x2, y2):
    a, c = _k((x1, y1)), _k((x2, y2))
    return (net, layer, min(a, c), max(a, c))


class Board:
    def __init__(self, path, base=None):
        """path : instantane de board_dump.py. base : cuivre fige (JSON tracks / vias) ;
        s'il est donne, toute piste et tout via de la carte qui n'est ni dans base ni dans le
        plan est considere comme a supprimer (voir extras)."""
        self.raw = json.load(open(path, encoding='utf-8'))
        self.base_t = self.base_v = None
        if base:
            bd = json.load(open(base, encoding='utf-8'))
            self.base_t = {_tkey(t[0], t[1], t[3], t[4], t[5], t[6]) for t in bd['tracks']}
            self.base_v = {(v[0], round(v[1], 3), round(v[2], 3)) for v in bd['vias']}
        self.fps = {f['ref']: f for f in self.raw['footprints']}
        self.place = {}      # ref -> (x, y, rot) pour les empreintes deplacees
        self.tracks = []     # pistes prevues : (net, layer, w, [(x, y), ...])
        self.vias = []       # vias prevus : (net, x, y, d, drill)
        self.dropped = set() # uuid de pistes existantes a supprimer
        self.zones = []      # zones prevues : dict(net, layer, pts, prio, conn, clr, minw, name)
        self._items = None

    # -------------------------------------------------------------- placement
    def put(self, ref, x, y, r=0.0):
        assert ref in self.fps, ref
        self.place[ref] = (x, y, r)
        self._items = None

    def pos(self, ref):
        if ref in self.place:
            return self.place[ref]
        f = self.fps[ref]
        return (f['x'], f['y'], f['rot'])

    def pads(self, ref):
        """Pastilles de l'empreinte a sa position prevue."""
        f = self.fps[ref]
        x, y, r = self.pos(ref)
        dr = r - f['rot']
        out = []
        for p in f['pads']:
            q = (p['x'] - f['x'], p['y'] - f['y'])
            if abs(dr) > 1e-9:
                q = rot(q, dr)
            px, py = x + q[0], y + q[1]
            pr = p['rot'] + dr
            g = pad_shape(px, py, p['w'], p['h'], pr, p['shape'], p.get('rr', 0.25))
            layers = tuple(l for l in p['layers'] if l in ('F.Cu', 'B.Cu'))
            hole = None
            if p['drill'] > 0:
                hole = stadium(px, py, p['drill'], p.get('drill_y', p['drill']), pr, 8)
            out.append(Item('pad', p['net'], layers, g, ref, p['num'], p['drill'], hole, ref in self.place, px, py,
                            pad=p, prot=pr))
        return out

    def pad(self, ref, num, idx=0):
        c = [p for p in self.pads(ref) if p.num == str(num)]
        return c[idx]

    def P(self, ref, num, idx=0):
        p = self.pad(ref, num, idx)
        return (round(p.x, 4), round(p.y, 4))

    def courtyard(self, ref):
        f = self.fps[ref]
        cy = f.get('courtyard')
        if not cy:
            return None
        x, y, r = self.pos(ref)
        dr = r - f['rot']
        poly = f.get('courtyard_poly')
        if poly and len(poly[0]) >= 3:
            pts = []
            for px, py in poly[0]:
                q = rot((px - f['x'], py - f['y']), dr)
                pts.append((x + q[0], y + q[1]))
            return Polygon(pts)
        cx, cyy = (cy[0] + cy[2]) / 2 - f['x'], (cy[1] + cy[3]) / 2 - f['y']
        w, h = cy[2] - cy[0], cy[3] - cy[1]
        c = rot((cx, cyy), dr)
        return rect_poly(x + c[0], y + c[1], w, h, dr)

    # ---------------------------------------------------------------- routage
    def track(self, net, layer, w, pts):
        pts = [(round(float(a), 4), round(float(b), 4)) for a, b in pts]
        for a, b in zip(pts, pts[1:]):
            assert a != b, (net, a)
        self.tracks.append((net, layer, w, pts))
        self._items = None
        return pts[-1]

    def via(self, net, x, y, d=0.6, drill=0.3):
        self.vias.append((net, round(float(x), 4), round(float(y), 4), d, drill))
        self._items = None
        return (x, y)

    def drop(self, *uuids):
        self.dropped.update(uuids)
        self._items = None

    def drop_seg(self, net, layer, a, b):
        """Supprime une piste existante designee par ses extremites (ordre indifferent)."""
        a, b = _k(a), _k(b)
        hits = [t for t in self.raw['tracks'] if t['net'] == net and t['layer'] == layer
                and {_k((t['x1'], t['y1'])), _k((t['x2'], t['y2']))} == {a, b}]
        assert len(hits) <= 1, (net, a, b, len(hits))
        if hits:
            self.drop(hits[0]['uuid'])
        self.gone = getattr(self, 'gone', [])
        self.gone.append((net, layer, a, b))
        return bool(hits)

    def zone(self, net, layer, pts, prio=0, conn=ZC_FULL, clr=CLR, minw=0.2, name='', gap=0.5, spoke=0.5):
        self.zones.append(dict(net=net, layer=layer, pts=[(round(x, 4), round(y, 4)) for x, y in pts], prio=prio,
                               conn=conn, clr=max(clr, CLR), minw=minw, name=name, gap=gap, spoke=spoke, planned=True))
        self._items = None

    # ------------------------------------------------------------------ items
    def items(self):
        if self._items is not None:
            return self._items
        out = []
        for ref in self.fps:
            out.extend(self.pads(ref))
        planned_t, planned_v = set(), set()
        for net, layer, w, pts in self.tracks:
            for a, c in zip(pts, pts[1:]):
                planned_t.add((net, layer, min(_k(a), _k(c)), max(_k(a), _k(c))))
        for net, x, y, d, drill in self.vias:
            planned_v.add((net, round(x, 3), round(y, 3)))
        for t in self.raw['tracks']:
            if t['uuid'] in self.dropped:
                continue
            key = _tkey(t['net'], t['layer'], t['x1'], t['y1'], t['x2'], t['y2'])
            if key in planned_t:
                continue      # deja applique : le plan fait foi
            if self.base_t is not None and key not in self.base_t:
                continue      # ni matrice ni plan : piste a supprimer (voir extras)
            g = LineString([(t['x1'], t['y1']), (t['x2'], t['y2'])]).buffer(t['w'] / 2, 8)
            out.append(Item('track', t['net'], (t['layer'],), g, w=t['w'], x=t['x1'], y=t['y1'], x2=t['x2'], y2=t['y2']))
        for v in self.raw['vias']:
            vk = (v['net'], round(v['x'], 3), round(v['y'], 3))
            if vk in planned_v:
                continue      # deja applique : le plan fait foi
            if self.base_v is not None and vk not in self.base_v:
                continue      # ni matrice ni plan : via a supprimer (voir extras)
            g = Point(v['x'], v['y']).buffer(v['d'] / 2, 24)
            out.append(Item('via', v['net'], ('F.Cu', 'B.Cu'), g, drill=v['drill'], hole=Point(v['x'], v['y']).buffer(v['drill'] / 2, 16), x=v['x'], y=v['y']))
        for net, layer, w, pts in self.tracks:
            for a, b in zip(pts, pts[1:]):
                g = LineString([a, b]).buffer(w / 2, 8)
                out.append(Item('track', net, (layer,), g, planned=True, w=w, x=a[0], y=a[1], x2=b[0], y2=b[1]))
        for net, x, y, d, drill in self.vias:
            g = Point(x, y).buffer(d / 2, 24)
            out.append(Item('via', net, ('F.Cu', 'B.Cu'), g, drill=drill, hole=Point(x, y).buffer(drill / 2, 16), planned=True, x=x, y=y))
        for z in self.zone_list():
            if z.get('small'):
                g = Polygon(z['pts'])
                out.append(Item('zone', z['net'], (z['layer'],), g, planned=bool(z.get('planned')), x=z['pts'][0][0], y=z['pts'][0][1]))
        self._items = out
        return out

    def extras(self):
        """Cuivre de la carte qui n'est ni dans la matrice figee ni dans le plan :
        (pistes a supprimer, vias en trop)."""
        if self.base_t is None:
            return [], []
        planned_t = {_tkey(n, l, *a, *c) for n, l, w, pts in self.tracks for a, c in zip(pts, pts[1:])}
        planned_v = {(n, round(x, 3), round(y, 3)) for n, x, y, d, dr in self.vias}
        et = [t for t in self.raw['tracks']
              if _tkey(t['net'], t['layer'], t['x1'], t['y1'], t['x2'], t['y2']) not in planned_t | self.base_t]
        ev = [v for v in self.raw['vias'] if (v['net'], round(v['x'], 3), round(v['y'], 3)) not in planned_v | self.base_v]
        return et, ev

    def zone_list(self):
        """Zones de cuivre : celles de la carte, plus celles du plan qui n'y sont pas encore."""
        outer, _ = self.board_area()
        out = []
        for z in self.raw['zones']:
            if z.get('is_rule_area'):
                continue
            for layer in z['layers']:
                if layer not in ('F.Cu', 'B.Cu'):
                    continue
                out.append(dict(net=z['net'], layer=layer, pts=[tuple(p) for p in z['outline'][0]], prio=z['prio'],
                                conn=z['pad_conn'], clr=max(z.get('clearance') or 0.0, CLR), minw=z['minw'],
                                gap=z['thermal_gap'], spoke=z['thermal_spoke'], name=z.get('name', '')))
        have = {(z['net'], z['layer'], tuple(_k(p) for p in z['pts'])) for z in out}
        for z in self.zones:
            if (z['net'], z['layer'], tuple(_k(p) for p in z['pts'])) not in have:
                out.append(dict(z))
        for z in out:      # une « petite » zone est verifiee comme un cuivre ordinaire
            z['small'] = Polygon(z['pts']).area < 0.5 * outer.area
        return out

    # ----------------------------------------------------------- verification
    def check(self, clr=CLR, verbose=True, region=None):
        its = self.items()
        if region:
            rb = box(*region)
            its = [i for i in its if i.geom.intersects(rb)]
        probs = []
        for layer in ('F.Cu', 'B.Cu'):
            li = [i for i in its if layer in i.layers]
            tree = STRtree([i.geom for i in li])
            for k, a in enumerate(li):
                if not a.planned:
                    continue
                for j in tree.query(a.geom.buffer(clr + 0.01)):
                    b = li[j]
                    if b is a or (b.planned and j < k):
                        continue
                    if a.net == b.net and a.net != '':
                        continue
                    if a.ref and a.ref == b.ref and a.kind == 'pad' and b.kind == 'pad':
                        continue  # pastilles d'une meme empreinte
                    d = a.geom.distance(b.geom)
                    if 'zone' in (a.kind, b.kind):
                        if d > 1e-9:
                            continue      # KiCad degage la zone autour du cuivre voisin
                    if d < clr - 1e-6:
                        probs.append((round(d, 3), layer, self._desc(a), self._desc(b)))
        # trous
        holes = [i for i in its if i.hole is not None]
        tree = STRtree([i.geom for i in its])
        for h in holes:
            for j in tree.query(h.hole.buffer(HOLE_CLR + 0.01)):
                b = its[j]
                if b is h or (b.net == h.net and b.net != ''):
                    continue
                if not (h.planned or b.planned):
                    continue
                if h.ref and h.ref == b.ref:
                    continue
                if b.kind == 'zone':
                    continue
                d = h.hole.distance(b.geom)
                if d < HOLE_CLR - 1e-6:
                    probs.append((round(d, 3), 'trou', self._desc(h), self._desc(b)))
        # bord de carte
        outer, cuts = self.board_area()
        edge = self.raw['rules'].get('edge_clearance', EDGE_CLR)
        keep = outer.buffer(-edge)
        for c in cuts:
            keep = keep.difference(c.buffer(edge))
        for a in its:
            if a.planned and a.kind in ('track', 'via') and not keep.contains(a.geom):
                probs.append((0.0, 'bord', self._desc(a), 'contour de carte'))
        # cours
        refs = [r for r in self.place if self.courtyard(r) is not None]
        for i, a in enumerate(refs):
            for b in refs[i + 1:]:
                ca, cb = self.courtyard(a), self.courtyard(b)
                if ca.intersection(cb).area > 1e-4:
                    probs.append((round(-ca.intersection(cb).area, 3), 'cour', a, b))
        if verbose:
            for p in sorted(probs, key=lambda p: str(p[1:])):
                print('  KO', p)
            print('verification : %d probleme(s)' % len(probs))
        return probs

    def _desc(self, i):
        if i.kind == 'pad':
            return 'pad %s.%s[%s]' % (i.ref, i.num, i.net)
        if i.kind == 'via':
            return 'via[%s]@(%.2f,%.2f)%s' % (i.net, i.x, i.y, '*' if i.planned else '')
        if i.kind == 'zone':
            return 'zone[%s]@(%.2f,%.2f)' % (i.net, i.x, i.y)
        return 'piste[%s]@(%.2f,%.2f)%s' % (i.net, i.x, i.y, '*' if i.planned else '')

    # --------------------------------------------------- contour de la carte
    def board_area(self):
        """(contour exterieur, [decoupes interieures]) d'apres Edge.Cuts."""
        if getattr(self, '_area', None):
            return self._area
        segs = []
        for d in self.raw['drawings']:
            if d['layer'] != 'Edge.Cuts' or 'shape' not in d:
                continue
            if d['shape'] == 'Line':
                segs.append(LineString([(d['x1'], d['y1']), (d['x2'], d['y2'])]))
            elif d['shape'] == 'Arc':
                segs.append(LineString(arc_points(d)))
            elif d['shape'] == 'Rect':
                segs.append(box(min(d['x1'], d['x2']), min(d['y1'], d['y2']), max(d['x1'], d['x2']), max(d['y1'], d['y2'])).exterior)
            elif d['shape'] == 'Circle':
                segs.append(Point(d['cx'], d['cy']).buffer(d['radius'], 32).exterior)
        polys = sorted(polygonize(unary_union(segs)), key=lambda p: -p.area)
        assert polys, 'contour de carte introuvable'
        outer = Polygon(polys[0].exterior)
        cuts = [Polygon(p.exterior) for p in polys[1:] if outer.contains(p.representative_point())]
        self._area = (outer, cuts)
        return self._area

    # ------------------------------------------- simulation du remplissage
    def _spokes(self, i, z):
        """Rayons de frein thermique d'une pastille : [(polygone, point de test)]."""
        p = i.pad
        w, h = p['w'], p['h']
        sw = min(z['spoke'], w, h)
        if sw < z['minw']:
            return []
        ext = z['gap'] + EPS + z['minw'] / 2
        ang = p.get('spoke_angle', 90.0)
        round_pad = p['shape'] == 0 or (p['shape'] == 2 and abs(w - h) < 1e-6)
        out = []
        for k in range(4):
            a = math.radians(90.0 * k + (0.0 if round_pad else ang))
            dx, dy = math.cos(a), math.sin(a)
            t = min((w / 2 + ext) / abs(dx) if abs(dx) > 1e-9 else 1e9, (h / 2 + ext) / abs(dy) if abs(dy) > 1e-9 else 1e9)
            ix, iy = dx * t, dy * t
            sx, sy = -dy * sw / 2, dx * sw / 2
            loc = [(sx, sy), (-sx, -sy), (ix - sx, iy - sy), (ix + sx, iy + sy)]
            tp = (ix, iy)
            extra = (ang if round_pad else 0.0)
            pts = [rot(rot(q, -extra), i.prot) for q in loc]
            tp = rot(rot(tp, -extra), i.prot)
            out.append((Polygon([(i.x + q[0], i.y + q[1]) for q in pts]), Point(i.x + tp[0], i.y + tp[1])))
        return out

    def fill(self, net, layer, verbose=False):
        """Simule le remplissage des zones `net` de la couche `layer`.

        Retourne une liste de dict(zone, islands=[Polygon], spokes={(ref, num, x, y): n}).
        """
        key = (net, layer)
        self._fills = getattr(self, '_fills', {})
        if self._items is not None and key in self._fills and self._fills[key][0] is self._items:
            return self._fills[key][1]
        its = self.items()
        outer, cuts = self.board_area()
        edge = self.raw['rules'].get('edge_clearance', EDGE_CLR)
        allowed = outer.buffer(-(edge + ZONE_MARGIN))
        for c in cuts:
            allowed = allowed.difference(c.buffer(edge + ZONE_MARGIN))
        zones = self.zone_list()
        res = []
        for z in sorted([z for z in zones if z['net'] == net and z['layer'] == layer], key=lambda z: -z['prio']):
            hw = z['minw'] / 2 - EPS
            clr = z['clr'] + ZONE_MARGIN
            area = Polygon(z['pts']).intersection(allowed)
            bb = area.buffer(2.0)
            knock, rings, thermal = [], [], []
            for i in its:
                if i.kind == 'zone' or not i.geom.intersects(bb):
                    continue
                on = layer in i.layers
                same = i.net == net
                if i.kind == 'pad':
                    conn = i.pad.get('zone_conn', -1)
                    conn = z['conn'] if conn == -1 else conn
                    if conn == ZC_THT_THERMAL:
                        conn = ZC_THERMAL if i.pad['attr'] == PAD_PTH else ZC_FULL
                    if same and on:
                        if conn == ZC_THERMAL:
                            rings.append(i.geom.buffer(z['gap'], 6))
                            thermal.append(i)
                        elif conn == ZC_NONE:
                            knock.append(i.geom.buffer(clr, 6))
                    elif on:
                        knock.append(i.geom.buffer(clr, 6))
                    if i.hole is not None and not same:
                        knock.append(i.hole.buffer(max(HOLE_CLR, clr if on else 0.0) + ZONE_MARGIN, 6))
                elif not same and on:
                    knock.append(i.geom.buffer(clr, 6))
            for oz in zones:      # zones prioritaires d'un autre net
                if oz['layer'] == layer and oz['net'] != net and oz['prio'] > z['prio']:
                    knock.append(Polygon(oz['pts']).buffer(max(clr, oz['clr'] + ZONE_MARGIN), 6))
                elif oz['layer'] == layer and oz['net'] == net and oz['prio'] > z['prio']:
                    knock.append(Polygon(oz['pts']))
            holes = unary_union(knock) if knock else Polygon()
            fill0 = area.difference(unary_union(rings)) if rings else area
            test = opening(fill0.difference(holes), hw)
            cand = []
            for i in thermal:
                for poly, tp in self._spokes(i, z):
                    cand.append((i, poly, tp))
            kept = [test.contains(tp) for _, _, tp in cand]
            if cand:
                tree = STRtree([c[1] for c in cand])
                for n, (i, poly, tp) in enumerate(cand):
                    if kept[n]:
                        continue
                    for m in tree.query(tp):
                        if m != n and cand[m][1].contains(tp) and poly.contains(cand[m][2]):
                            kept[n] = True
                            break
            spokes = [c[1] for c, k in zip(cand, kept) if k]
            fill1 = unary_union([fill0] + spokes).difference(holes)
            shr = fill1.buffer(-hw, 4)
            shr = [p for p in polys_of(shr) if max(p.bounds[2] - p.bounds[0], p.bounds[3] - p.bounds[1]) >= z['minw']]
            fill2 = unary_union(shr).buffer(hw, 4) if shr else Polygon()
            fill3 = fill2.intersection(area).difference(holes)
            drilled = [i.hole for i in thermal if i.hole is not None]
            if drilled:                       # pas de cuivre dans les trous des pastilles raccordees
                fill3 = fill3.difference(unary_union(drilled))
            islands = [p for p in polys_of(fill3) if p.area > 1e-4]
            # ilots sans aucune pastille / via / piste du net : supprimes par KiCad
            mine = [i for i in its if i.net == net and layer in i.layers and i.kind != 'zone']
            tree = STRtree([i.geom for i in mine]) if mine else None
            live = []
            for p in islands:
                ok = False
                for j in (tree.query(p) if tree is not None else []):
                    if mine[j].geom.intersection(p).area > 1e-5:
                        ok = True
                        break
                if ok:
                    live.append(p)
            # nombre de rayons par pastille thermique, compte comme le DRC. Un rayon qui mene a un
            # ilot ne touchant aucun autre cuivre du net (ilot « isole », accroche a cette seule
            # pastille) n'est pas compte : KiCad le signale comme frein thermique incomplet.
            lone = []
            for p in live:
                pk = set()
                for j in (tree.query(p) if tree is not None else []):
                    if mine[j].geom.intersection(p).area > 1e-5:
                        m = mine[j]
                        pk.add((m.kind, m.ref, m.num, round(m.x, 3), round(m.y, 3)))
                pads_ = {k for k in pk if k[0] == 'pad'}
                lone.append(next(iter(pads_))[1:] if len(pk) == len(pads_) == 1 else None)
            nsp = {}
            for i in thermal:
                me = (i.ref, i.num, round(i.x, 3), round(i.y, 3))
                ok_isl = [p for p, l in zip(live, lone) if l != me]
                fillu = unary_union(ok_isl) if ok_isl else Polygon()
                ring = i.geom.buffer(z['gap'] / 2, 8)
                cut = fillu.intersection(ring.exterior)
                n = len(getattr(cut, 'geoms', [cut])) if not cut.is_empty else 0
                if n > 1 and not cut.is_empty:
                    # le point de depart de l'anneau peut couper un rayon en deux
                    start = Point(ring.exterior.coords[0])
                    if fillu.buffer(1e-6).contains(start):
                        n -= 1
                if n > 0:
                    for t in mine:
                        if t.kind != 'track':
                            continue
                        a, b = Point(t.x, t.y), Point(t.x2, t.y2)
                        if (ring.contains(a) and fillu.contains(b)) or (ring.contains(b) and fillu.contains(a)):
                            n += 1
                nsp[(i.ref, i.num, round(i.x, 3), round(i.y, 3))] = n
            res.append(dict(zone=z, islands=live, spokes=nsp, removed=len(islands) - len(live)))
        self._fills[key] = (its, res)
        return res

    # ------------------------------------------------------------ connexite
    def connectivity(self, nets=None, verbose=True, planes=True):
        """Les pastilles de chaque net sont-elles reliees par le cuivre prevu ?

        Les zones (plans VSS / VDD) sont simulees : un ilot ne relie que le cuivre
        qu'il recouvre reellement. Deux cuivres qui se touchent seulement par un
        bord ne sont pas consideres comme relies (comme dans KiCad).
        """
        its = [i for i in self.items() if i.kind != 'zone']
        bynet = {}
        for i in its:
            if i.net and not i.net.startswith('unconnected'):
                bynet.setdefault(i.net, []).append(i)
        zone_nets = {(z['net'], z['layer']) for z in self.zone_list()} if planes else set()
        bad, starved = [], []
        min_spokes = self.raw['rules'].get('min_spokes', 2)
        for net, li in sorted(bynet.items()):
            if nets and net not in nets:
                continue
            li = list(li)
            npad = len(li)
            isl = []
            for layer in ('F.Cu', 'B.Cu'):
                if (net, layer) in zone_nets:
                    for r in self.fill(net, layer):
                        for p in r['islands']:
                            isl.append(Item('island', net, (layer,), p, x=p.representative_point().x, y=p.representative_point().y))
                        for (ref, num, x, y), n in r['spokes'].items():
                            if 0 < n < min_spokes:
                                starved.append((net, layer, '%s.%s' % (ref, num), (x, y), n))
            li += isl
            parent = list(range(len(li)))

            def find(a):
                while parent[a] != a:
                    parent[a] = parent[parent[a]]
                    a = parent[a]
                return a

            tree = STRtree([i.geom for i in li])
            for k, a in enumerate(li):
                for j in tree.query(a.geom):
                    if j <= k:
                        continue
                    b = li[j]
                    if not (set(a.layers) & set(b.layers)):
                        continue
                    if a.kind == 'pad' and b.kind == 'pad' and a.ref == b.ref and a.x == b.x and a.y == b.y:
                        parent[find(k)] = find(j)        # pastilles superposees d'une meme empreinte
                        continue
                    if a.geom.intersection(b.geom).area > 1e-5:
                        parent[find(k)] = find(j)
            groups = {}
            for k, a in enumerate(li[:npad]):
                if a.kind == 'pad':
                    groups.setdefault(find(k), []).append('%s.%s' % (a.ref, a.num))
            if len(groups) > 1:
                gs = sorted(groups.values(), key=len)
                bad.append((net, gs))
        if verbose:
            for net, gs in bad:
                print('  NON RELIE %-28s %d groupes : %s' % (net, len(gs), ' | '.join(','.join(g[:8]) + ('...' if len(g) > 8 else '') for g in gs[:-1][:14])))
            for s in starved:
                print('  FREIN THERMIQUE INCOMPLET', s)
            print('connexite : %d net(s) incomplets, %d frein(s) thermique(s) incomplet(s)' % (len(bad), len(starved)))
        return bad + starved

    def compare_fills(self, verbose=True):
        """Compare la simulation aux ilots reellement calcules par KiCad (dump --fills)."""
        real = self.raw.get('fills')
        if not real:
            print('pas de remplissage reel dans l\'instantane (board_dump.py --fills)')
            return None
        worst = 0.0
        for net, layer in sorted({(f['net'], f['layer']) for f in real}):
            rp = []
            for f in real:
                if f['net'] == net and f['layer'] == layer:
                    p = Polygon(f['pts'], f['holes'])
                    rp.append(p if p.is_valid else p.buffer(0))
            sim = [p for r in self.fill(net, layer) for p in r['islands']]
            ru, su = unary_union(rp), unary_union(sim)
            only_r, only_s = ru.difference(su), su.difference(ru)
            thick_r = opening(only_r, 0.06)
            thick_s = opening(only_s, 0.06)
            worst = max(worst, thick_r.area, thick_s.area)
            if verbose:
                print('%s %s : KiCad %d ilots (%.0f mm2) / simulation %d ilots (%.0f mm2) ; ecarts > 0.12 mm : +%.2f / -%.2f mm2'
                      % (net, layer, len(rp), ru.area, len(sim), su.area, thick_s.area, thick_r.area))
                for tag, g in (('simule seulement', thick_s), ('KiCad seulement', thick_r)):
                    for p in sorted(polys_of(g), key=lambda p: -p.area)[:8]:
                        c = p.representative_point()
                        print('     %s : %.2f mm2 vers (%.1f, %.1f)' % (tag, p.area, c.x, c.y))
        return worst

    # ------------------------------------------------- plan <-> carte reelle
    def emit(self, outdir):
        """Ecrit placements.json et routes.json (ce que le plan demande a la carte)."""
        import pathlib
        outdir = pathlib.Path(outdir)
        outdir.mkdir(exist_ok=True)
        pl = [{"reference": r, "x": round(x, 4), "y": round(y, 4), "rotation": float(a)} for r, (x, y, a) in sorted(self.place.items())]
        (outdir / 'placements.json').write_text(json.dumps(pl, indent=0), encoding='utf-8')
        segs = [{"net": n, "layer": l, "w": w, "x1": a[0], "y1": a[1], "x2": c[0], "y2": c[1]}
                for n, l, w, pts in self.tracks for a, c in zip(pts, pts[1:])]
        vias = [{"net": n, "x": x, "y": y, "d": d, "drill": dr} for n, x, y, d, dr in self.vias]
        zones = [{"net": z['net'], "layer": z['layer'], "name": z['name'], "priority": z['prio'],
                  "pts": [[round(x, 4), round(y, 4)] for x, y in z['pts']]} for z in self.zones]
        (outdir / 'routes.json').write_text(json.dumps({"segs": segs, "vias": vias, "zones": zones}, indent=0), encoding='utf-8')
        print('placements %d | segments %d | vias %d | zones %d' % (len(pl), len(segs), len(vias), len(zones)))

    def verify(self):
        """Chaque composant, piste et via du plan est-il sur la carte, et rien de plus ?"""
        R = lambda v: round(v, 3)
        have_t = {_tkey(t['net'], t['layer'], t['x1'], t['y1'], t['x2'], t['y2']) + (R(t['w']),) for t in self.raw['tracks']}
        have_v = {(v['net'], R(v['x']), R(v['y'])) for v in self.raw['vias']}
        miss = 0
        for n, l, w, pts in self.tracks:
            for a, c in zip(pts, pts[1:]):
                if _tkey(n, l, *a, *c) + (R(w),) not in have_t:
                    miss += 1
                    print('  piste absente', n, l, w, a, c)
        for n, x, y, d, dr in self.vias:
            if (n, R(x), R(y)) not in have_v:
                miss += 1
                print('  via absent', n, x, y)
        moved = 0
        for ref, (x, y, a) in self.place.items():
            f = self.fps[ref]
            if abs(f['x'] - x) > 0.002 or abs(f['y'] - y) > 0.002 or abs(((f['rot'] - a + 180) % 360) - 180) > 0.01:
                moved += 1
                print('  composant deplace', ref, (f['x'], f['y'], f['rot']), 'plan', (x, y, a))
        et, ev = self.extras()
        for t in et:
            print('  piste en trop', t['net'], t['layer'], (t['x1'], t['y1']), (t['x2'], t['y2']))
        for v in ev:
            print('  via en trop', v['net'], (v['x'], v['y']))
        print('verification carte / plan : %d element(s) de routage absents, %d en trop, %d composant(s) deplaces'
              % (miss, len(et) + len(ev), moved))
        return miss + moved + len(et) + len(ev)

    def report_fills(self):
        """Ilots de cuivre simules par zone, et comparaison a ceux de KiCad si l'instantane les contient."""
        for net, layer in sorted({(z['net'], z['layer']) for z in self.zone_list()}):
            for r in self.fill(net, layer):
                isl = sorted(r['islands'], key=lambda p: -p.area)
                print('%s %s %s : %d ilot(s) %s' % (net, layer, r['zone']['name'] or '(plan)', len(isl), [round(p.area, 1) for p in isl[:12]]))
        return self.compare_fills()

    # ------------------------------------------------------------------ rendu
    def render(self, region, path, scale=30, labels=True, title=None, fills=()):
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        from matplotlib.patches import PathPatch, Polygon as MP
        from matplotlib.path import Path

        x0, y0, x1, y1 = region
        rb = box(*region)
        fig, ax = plt.subplots(figsize=((x1 - x0) * scale / 100, (y1 - y0) * scale / 100), dpi=100)
        ax.set_xlim(x0, x1)
        ax.set_ylim(y1, y0)
        ax.set_aspect('equal')
        ax.set_facecolor('#101418')
        col = {'F.Cu': '#d0453a', 'B.Cu': '#3f7fd9'}
        pal = ['#2f6f4f', '#b5651d', '#7b3fa0', '#1f77b4', '#c23b5a', '#8c8c2a', '#2aa198', '#d17fd1', '#a05a2c']

        def draw(g, **kw):
            if g.is_empty:
                return
            for poly in (g.geoms if hasattr(g, 'geoms') else [g]):
                if not isinstance(poly, Polygon):
                    continue
                if poly.interiors:
                    verts, codes = [], []
                    for ring in [poly.exterior] + list(poly.interiors):
                        cs = list(ring.coords)
                        verts += cs
                        codes += [Path.MOVETO] + [Path.LINETO] * (len(cs) - 2) + [Path.CLOSEPOLY]
                    ax.add_patch(PathPatch(Path(verts, codes), **kw))
                else:
                    ax.add_patch(MP(list(poly.exterior.coords), closed=True, **kw))

        for net, layer in fills:          # ilots simules, une couleur par ilot
            isl = sorted([p for r in self.fill(net, layer) for p in r['islands']], key=lambda p: -p.area)
            for k, p in enumerate(isl):
                if p.intersects(rb):
                    draw(p.intersection(rb.buffer(1)), fc=pal[k % len(pal)], ec='none', alpha=0.8, zorder=0.5)
                    c = p.intersection(rb).representative_point()
                    ax.text(c.x, c.y, str(k), color='white', fontsize=8, ha='center', va='center', zorder=12, weight='bold')
        its = [i for i in self.items() if i.geom.intersects(rb)]
        for layer, z in (('F.Cu', 1), ('B.Cu', 2)):
            for i in its:
                if layer not in i.layers:
                    continue
                a = 0.9 if i.planned else 0.5
                if fills and i.kind == 'track':
                    fc = '#ffffff' if layer == fills[0][1] else col[layer]
                    draw(i.geom, fc=fc, ec='#ffe66d' if i.planned else 'none', lw=0.5, alpha=0.95 if layer == fills[0][1] else 0.5, zorder=z)
                elif i.kind == 'track':
                    draw(i.geom, fc=col[layer], ec='none', alpha=a if layer == 'B.Cu' else (0.75 if i.planned else 0.45), zorder=z)
                elif i.kind == 'zone':
                    draw(i.geom, fc=col[layer], ec='white', lw=0.4, alpha=0.35, zorder=z)
                elif i.kind == 'pad':
                    fc = col[layer] if len(i.layers) == 1 else '#c8a23c'
                    if fills:
                        fc = ('#ffd24d' if i.net == fills[0][0] else '#e0e0e0') if fills[0][1] in i.layers else 'none'
                    draw(i.geom, fc=fc, ec='white' if i.planned else ('#d0453a' if fc == 'none' else 'none'), lw=0.4,
                         alpha=0.75 if layer == 'B.Cu' or len(i.layers) > 1 else 0.4, zorder=z + 2)
        for i in its:
            if i.kind == 'via':
                draw(i.geom, fc='#c8c8c8' if not i.planned else '#ffe66d', ec='black', lw=0.3, zorder=6)
            if i.hole is not None:
                draw(i.hole, fc='black', ec='none', zorder=7)
        for ref in self.fps:
            f = self.fps[ref]
            if f['layer'] != 'B.Cu' and ref not in self.place:
                continue
            cy = self.courtyard(ref)
            if cy is None or not cy.intersects(rb):
                continue
            draw(cy, fc='none', ec='#7bd88f', lw=0.6, zorder=8, alpha=0.8)
            if labels:
                c = cy.centroid
                ax.text(c.x, c.y, ref, color='#e8ffe8', fontsize=max(4, scale / 6), ha='center', va='center', zorder=10)
        if labels:
            for i in its:
                if i.kind == 'pad' and (i.planned or fills) and i.net and scale >= 40 and (not fills or fills[0][1] in i.layers):
                    n = i.net.split('/')[-1].replace('unconnected-', 'nc')
                    ax.text(i.x, i.y, '%s\n%s' % (i.num, n[:10]), color='white' if not fills else 'black', fontsize=max(2.5, scale / 16), ha='center', va='center', zorder=11)
        outer, cuts = self.board_area()
        for ring in [outer.exterior] + [c.exterior for c in cuts]:
            xs, ys = zip(*ring.coords)
            ax.plot(xs, ys, color='#f0e68c', lw=1, zorder=9)
        ax.grid(True, color='#2a3038', lw=0.3)
        ax.tick_params(labelsize=6, colors='#a0a8b0')
        if title:
            ax.set_title(title, fontsize=8)
        fig.tight_layout(pad=0.3)
        fig.savefig(path)
        plt.close(fig)
        return path


def poly45(a, b, first='h'):
    """Chemin a -> b : un segment orthogonal puis une diagonale a 45 deg (ou l'inverse)."""
    (ax, ay), (bx, by) = a, b
    dx, dy = bx - ax, by - ay
    if abs(dx) < 1e-9 or abs(dy) < 1e-9 or abs(abs(dx) - abs(dy)) < 1e-9:
        return [a, b]
    d = min(abs(dx), abs(dy))
    sx, sy = math.copysign(1, dx), math.copysign(1, dy)
    if first == 'd':      # diagonale d'abord
        m = (ax + sx * d, ay + sy * d)
    else:                 # segment droit d'abord
        m = (bx - sx * d, by - sy * d)
    return [a, m, b]


def cli(build, views, argv, doc, extra_check=None):
    """Ligne de commande commune aux plans de carte : check | render | emit | verify | fills.

    build(snapshot) retourne la Board avec son plan ; views = {nom: (x0, y0, x1, y1, echelle)}.
    """
    import pathlib
    import sys
    if len(argv) < 3:
        sys.exit(doc)
    b = build(argv[1])
    cmd, args = argv[2], argv[3:]
    out = pathlib.Path(argv[0]).resolve().parent / 'build'
    if cmd == 'check':
        n = len(b.check()) + len(b.connectivity()) + (extra_check(b) if extra_check else 0)
        sys.exit(1 if n else 0)
    elif cmd == 'render':
        out.mkdir(exist_ok=True)
        masse = '--masse' in args
        names = [a for a in args if not a.startswith('--')]
        stem = pathlib.Path(argv[0]).stem.replace('_layout', '')
        for name, (x0, y0, x1, y1, sc) in views.items():
            if not names or name in names:
                b.render((x0, y0, x1, y1), str(out / ('vue_%s_%s.png' % (stem, name))), scale=sc, title=name,
                         labels=(name != 'carte'), fills=[('VSS', 'B.Cu')] if masse else ())
    elif cmd == 'emit':
        b.emit(out)
    elif cmd == 'verify':
        sys.exit(1 if b.verify() else 0)
    elif cmd == 'fills':
        b.report_fills()
    else:
        sys.exit(doc)
