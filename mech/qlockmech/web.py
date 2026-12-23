"""Modele 3D du site : un GLB leger, tire des memes pieces que les DXF, les plans et les rendus.

Repere glTF : origine au centre de l'horloge sur le mur, X a droite, Y vers le haut, Z vers la
piece, en metres. Un noeud par piece ; ``extras`` donne son groupe de la vue eclatee (``layer``) et
sa matiere (``mat``). En plus des positions et des normales, l'attribut ``_CELL`` porte le numero de la
lettre ou du point eclaire par cette LED ou ce puits, ou decoupe a cet endroit de la facade (rangee x
colonnes + colonne, puis les minutes +1 a +4), 255 ailleurs.
"""

from __future__ import annotations

import json
import struct
from pathlib import Path

import numpy as np
from build123d import Circle, Compound, Face, GeomType, Pos, chamfer

from . import parts as pm
from . import profiles
from .design import Design

TOL, ANG = 0.05, 0.27                       # finesse du maillage : 24 cotes pour un puits
BEVEL = 0.35                                # arete vive adoucie (mm) : elle accroche la lumiere
NONE = 255                                  # _CELL d'un sommet qui n'appartient a aucune lettre

# piece du modele -> (groupe de la vue eclatee, matiere). Ce qui n'est pas cite ne se voit pas.
VISIBLE = {
    "facade": ("facade", "pmma"), "pastilles_facade": ("facade", "acier"),
    "diffuseur": ("film", "film"), "vis_bloc": ("vis", "acier"),
    "aimants": ("aimants", "nickel"), "L1_bloc": ("bloc", "mdf"), "L2_bloc": ("bloc", "mdf"),
    "pcb_principal": ("carte", "carte"), "leds": ("carte", "led"),
    "esp32_carte": ("carte", "noir"), "esp32_blindage": ("carte", "acier"), "usb_c": ("carte", "acier"),
    "boutons": ("carte", "acier"), "poussoirs_service": ("carte", "acier"),
    "capteur_lumiere": ("carte", "noir"), "pile_rtc": ("carte", "acier"),
    "L1_cadre": ("cadre", "mdf"), "L2_cadre": ("cadre", "mdf"), "L3_cadre": ("cadre", "mdf"),
    "ecrou_de_retenue": ("ecrou", "laiton"), "L4_corps": ("cale", "mdf"),
    "fond": ("fond", "mdf"), "cabochons": ("fond", "noir"), "vis_de_retenue": ("fond", "acier"),
    "support_mural": ("support", "blanc"), "vis_murales": ("support", "acier"),
}


class Mesh:
    """Sommets, normales, attributs et triangles accumules face par face."""

    def __init__(self):
        self.pos, self.nor, self.cell, self.tri, self.n = [], [], [], [], 0

    def add(self, pos, nor, tri, cell):
        k = len(pos)
        self.pos.append(np.asarray(pos, float))
        self.nor.append(np.broadcast_to(nor, (k, 3)))
        self.cell.append(np.full(k, cell, np.uint8))
        self.tri.append(np.asarray(tri, np.uint32) + self.n)
        self.n += k


def _nearest_cell(D: Design, x: float, y: float, r: float) -> int:
    """Numero de la lettre ou de la minute dont le centre est a moins de ``r`` mm de (x, y)."""
    at = np.array(D.cells + [D.minute_positions[c] for c in D.p.minutes.order])
    d = np.hypot(at[:, 0] - x, at[:, 1] - y)
    return int(d.argmin()) if d.min() < r else NONE


def _add_solid(D: Design, mats: dict[str, Mesh], solid, lacquer, skip: tuple[float, ...], reach: float) -> None:
    """Maille un solide : ses parois de puits dans ``mats["puits"]``, ses autres faces laquees dans ``mats["laque"]``, la
    tranche des lettres de la facade dans ``mats["lettres"]``, le reste dans ``mats[""]``. ``skip`` : profondeurs des faces
    planes cachees par un collage ; ``reach`` : une petite face a moins de ``reach`` mm du centre d'une lettre porte son numero."""
    solid.mesh(TOL, ANG)
    for face in solid.faces():
        verts, tris = face.tessellate(TOL, ANG)
        if not tris:
            continue
        p, t = np.array([(v.X, v.Y, v.Z) for v in verts]), np.array(tris)
        fn = np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]])
        plane = face.geom_type == GeomType.PLANE
        if plane:
            n = fn.sum(0)
            n = n / np.linalg.norm(n)
            if abs(n[1]) > 0.99 and any(abs(p[0, 1] - d) < 1e-6 for d in skip):
                continue
        else:                               # normale lissee, y compris a la couture d'un cylindre
            _, key = np.unique(np.round(p, 5), axis=0, return_inverse=True)
            key = key.ravel()
            acc = np.zeros((key.max() + 1, 3))
            for c in range(3):
                np.add.at(acc, key[t[:, c]], fn)
            n = acc[key] / np.linalg.norm(acc[key], axis=1, keepdims=True)
        lo, hi = p.min(0), p.max(0)
        small = reach and max(hi[0] - lo[0], hi[2] - lo[2]) < 40
        cell = _nearest_cell(D, (lo[0] + hi[0]) / 2, (lo[2] + hi[2]) / 2, reach) if small else NONE
        if reach > 10 and cell != NONE:     # facade : la tranche des lettres prend la lumiere comme une face avant
            mats["lettres"].add(p, (0.0, 1.0, 0.0), t, cell)
            continue
        coat = "" if not lacquer or not lacquer(lo, hi, BEVEL + 0.1) else "laque" if cell == NONE else "puits"
        mats[coat].add(p, n, t, cell)


def _faces(D: Design, m: Mesh, faces, depth: float, reach: float) -> None:
    """Faces planes tournees vers l'avant, posees a la profondeur ``depth`` : dessus des LED, fond des trous d'aimants."""
    for f in faces:
        verts, tris = f.tessellate(0.02, 0.2)
        p = np.array([(v.X, depth, v.Y) for v in verts])
        c = (p.min(0) + p.max(0)) / 2
        t = np.array(tris)
        a, b, d = p[t[0]]
        if np.cross(b - a, d - a)[1] < 0:
            t = t[:, ::-1]
        m.add(p, (0.0, 1.0, 0.0), t, _nearest_cell(D, c[0], c[2], reach))


def _soften(shape, edges):
    try:
        return chamfer(edges, BEVEL)
    except Exception:                       # arete trop courte : la piece reste a angles vifs
        return shape


def _bevelled_facade(D: Design, facade):
    """La facade aux aretes exterieures adoucies. Le chanfrein se fait sur une plaque pleine (il prendrait 20 s sur la
    plaque decoupee), qui recoit ensuite les ajours et leur tranche."""
    t, wide = D.p.facade.t, lambda face: face.area > D.size ** 2 / 2
    plate = pm.slab(profiles.body_square(D), D.d_facade_back + t, t)
    holes = {round(f.center().Y, 3): f.inner_wires() for f in facade.faces() if wide(f)}
    out = [f for f in facade.faces() if f.area < D.size]            # tranche des lettres et des points
    for f in _soften(plate, plate.edges()).faces():
        if wide(f):
            cut = Face(f.outer_wire(), holes[round(f.center().Y, 3)])
            f = cut if cut.normal_at().Y * f.normal_at().Y > 0 else -cut
        out.append(f)
    return Compound(out)


def meshes(D: Design, built: dict[str, pm.Part]) -> dict[str, tuple[Mesh, str, str]]:
    """Maillage de chaque piece visible, en repere monde (mm) : nom -> (maillage, groupe, matiere)."""
    q, lay, s = D.panels, D.layers, D.size
    glued = {"L1_bloc": (q["L2"].d_front,), "L2_bloc": (q["L2"].d_front,),
             "L1_cadre": (lay["L2"].d_front,), "L2_cadre": (lay["L2"].d_front, lay["L3"].d_front), "L3_cadre": (lay["L3"].d_front,)}
    rim = lambda e: all(min(abs(v.X), abs(v.X - s)) < 1e-6 or min(abs(v.Z), abs(v.Z - s)) < 1e-6 for v in e.vertices())
    out = {}
    for name, (layer, mat) in VISIBLE.items():
        shape = built[name].shape
        if name == "facade":
            shape = _bevelled_facade(D, shape)
        # un jeu plus fin qu'un pixel ferait un pointille : aucun autour des aimants, 0,8 mm autour du bloc, et la
        # laque cache le raccord des deux equerres de L3
        elif name == "aimants":
            shape = pm.magnets(D, D.p.magnets.hole_d)
        elif name == "L3_cadre":
            shape = pm.slab(profiles.frame(D), lay["L3"].d_front, lay["L3"].t)
        elif name in ("L1_bloc", "L2_bloc"):
            shape = shape & pm.slab(profiles.diffuser(D), q["L1"].d_front, s)      # contour du film, 0,5 mm en retrait
        elif name in ("L1_cadre", "fond"):  # seules aretes visibles du corps assemble : devant et derriere
            d = lay["L1"].d_front if name == "L1_cadre" else D.d_panel_out
            shape = _soften(shape, [e for e in shape.edges() if rim(e) and all(abs(v.Y - d) < 1e-6 for v in e.vertices())])
        mats = {"": Mesh(), "laque": Mesh(), "puits": Mesh(), "lettres": Mesh()}
        reach = {"L1_bloc": 1.0, "L2_bloc": 1.0, "leds": 1.0, "facade": 14.0}.get(name, 0.0)
        for solid in shape.solids() or [shape]:
            _add_solid(D, mats, solid, built[name].lacquer, glued.get(name, ()), reach)
        if name == "L2_bloc":               # au fond des trous des aimants
            _faces(D, mats[""], [(Pos(*p) * Circle(D.p.magnets.hole_d / 2)).faces()[0] for p in D.p.magnets.positions], q["L2"].d_front, 1.0)
        out |= {f"{name}_{k}" if k else name: (m, layer, k or mat) for k, m in mats.items() if m.n}

    m = Mesh()                              # fenetre ronde des LED 5050
    _faces(D, m, [(Pos(*c) * Circle(1.95)).faces()[0] for c in D.cells + list(D.minute_positions.values())],
           D.d_pcb_front + D.p.leds.height + 0.02, 1.0)
    out["fenetres"] = (m, "carte", "fenetres")
    return out


def write_glb(D: Design, built: dict[str, pm.Part], path: Path) -> dict:
    """Ecrit le GLB (positions sur 16 bits, normales sur 8 : KHR_mesh_quantization) ; renvoie son bilan."""
    wall = D.d_panel_out - D.p.wall_bracket.t
    c = D.size / 2
    blob, views, accs, nodes, gl_meshes, total = bytearray(), [], [], [], [], [0, 0]

    def push(arr, comp, kind, target, **extra) -> int:
        while len(blob) % 4:
            blob.append(0)
        stride = {"byteStride": arr.strides[0]} if target == 34962 else {}
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": arr.nbytes, "target": target, **stride})
        blob.extend(arr.tobytes())
        accs.append({"bufferView": len(views) - 1, "componentType": comp, "count": len(arr), "type": kind, **extra})
        return len(accs) - 1

    for name, (m, layer, mat) in meshes(D, built).items():
        p, n = np.vstack(m.pos), np.vstack(m.nor)
        p = np.column_stack([p[:, 0] - c, c - p[:, 2], p[:, 1] - wall]) / 1000.0
        n = np.column_stack([n[:, 0], -n[:, 2], n[:, 1]])
        mid = (p.min(0) + p.max(0)) / 2
        half = float(max((p.max(0) - p.min(0)).max() / 2, 1e-6))
        qp = np.zeros((len(p), 4), np.int16)
        qp[:, :3] = np.round((p - mid) / half * 32767)
        qn = np.zeros((len(p), 4), np.int8)
        qn[:, :3] = np.round(n * 127)
        ids = np.zeros((len(p), 4), np.uint8)
        ids[:, 0] = np.concatenate(m.cell)
        tri = np.vstack(m.tri).ravel()
        small = len(p) < 65536
        attrs = {
            "POSITION": push(qp, 5122, "VEC3", 34962, normalized=True, min=qp[:, :3].min(0).tolist(), max=qp[:, :3].max(0).tolist()),     # bornes en entiers bruts
            "NORMAL": push(qn, 5120, "VEC3", 34962, normalized=True),
            "_CELL": push(ids, 5121, "SCALAR", 34962),
        }
        gl_meshes.append({"name": name, "primitives": [{"attributes": attrs, "indices": push(tri.astype(np.uint16 if small else np.uint32), 5123 if small else 5125, "SCALAR", 34963)}]})
        nodes.append({"name": name, "mesh": len(gl_meshes) - 1, "translation": mid.tolist(), "scale": [half] * 3, "extras": {"layer": layer, "mat": mat}})
        total[0] += len(p)
        total[1] += len(tri) // 3

    while len(blob) % 4:
        blob.append(0)
    doc = {"asset": {"version": "2.0", "generator": "qlockmech"}, "extensionsUsed": ["KHR_mesh_quantization"], "extensionsRequired": ["KHR_mesh_quantization"],
           "scene": 0, "scenes": [{"nodes": list(range(len(nodes)))}], "nodes": nodes, "meshes": gl_meshes,
           "accessors": accs, "bufferViews": views, "buffers": [{"byteLength": len(blob)}]}
    head = json.dumps(doc, separators=(",", ":")).encode()
    head += b" " * (-len(head) % 4)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(head) + 8 + len(blob)) + struct.pack("<I4s", len(head), b"JSON") + head
                     + struct.pack("<I4s", len(blob), b"BIN\0") + bytes(blob))
    return {"pieces": len(nodes), "sommets": total[0], "triangles": total[1], "octets": path.stat().st_size}
