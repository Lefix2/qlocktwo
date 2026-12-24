"""Rendus PNG hors ecran (PyVista / VTK) de l'assemblage.

Repere monde : X droite, Y vers l'avant (facade), Z vers le bas. Les vues
d'ensemble utilisent donc "haut" = -Z ; les coupes sont presentees facade en
haut, mur en bas, haut de l'horloge a gauche.
"""

from __future__ import annotations

import math
import os
import time
from dataclasses import replace
from pathlib import Path

import numpy as np
import pyvista as pv

from .design import Design
from .parts import C_LACQUER, Part


def _save_png(img, out: Path, tries: int = 8) -> None:
    """Ecrit le PNG ; reessaie si le fichier est momentanement verrouille (apercu, synchro...)."""
    from PIL import Image

    tmp = out.with_suffix(".tmp.png")
    Image.fromarray(img).save(tmp)
    for k in range(tries):
        try:
            os.replace(tmp, out)
            return
        except OSError:
            time.sleep(0.4 * (k + 1))
    os.replace(tmp, out)


UP_CLOCK = (0.0, 0.0, -1.0)
UP_FRONT = (0.0, 1.0, 0.0)
BACKGROUND = "white"
EDGE_COLOR = (0.13, 0.13, 0.15)
EDGE_ON_BLACK = (0.62, 0.62, 0.60)       # sur une piece noire : les lettres de la facade


def to_mesh(shape, tol: float = 0.05, ang: float = 0.25) -> pv.PolyData:
    verts, tris = shape.tessellate(tol, ang)
    pts = np.array([(v.X, v.Y, v.Z) for v in verts], dtype=float)
    faces = np.hstack([np.full((len(tris), 1), 3), np.array(tris, dtype=np.int64)]).ravel()
    return pv.PolyData(pts, faces)


def part_mesh(shape) -> pv.PolyData:
    """Maillage d'une piece : une surface fermee PAR SOLIDE.

    Deux solides qui se touchent ne doivent pas partager leurs sommets, sinon la coupe ne sait
    plus boucher la surface. La tolerance rapproche les sommets communs a deux faces d'un meme
    solide, qui peuvent differer au dernier chiffre.
    """
    solids = shape.solids() or [shape]
    meshes = [to_mesh(s).clean(tolerance=1e-5, absolute=True) for s in solids]
    return meshes[0] if len(meshes) == 1 else meshes[0].append_polydata(*meshes[1:])


class Scene:
    """Maillages mis en cache d'un jeu de pieces, pour enchainer les vues."""

    def __init__(self, parts: dict[str, Part]):
        self.parts = parts
        self._mesh: dict[str, pv.PolyData] = {}

    def mesh(self, name: str) -> pv.PolyData:
        if name not in self._mesh:
            self._mesh[name] = part_mesh(self.parts[name].shape)
        return self._mesh[name]

    def carved(self, names: tuple[str, ...], tool: str) -> Scene:
        """La meme scene, ou les pieces ``names`` sont creusees a la forme de ``tool`` : une vis a bois
        ecarte le bois, sans quoi la coupe montrerait deux matieres au meme endroit."""
        solids = self.parts[tool].shape.solids()
        cut = Scene({k: replace(p, shape=p.shape - solids) if k in names else p for k, p in self.parts.items()})
        cut._mesh = {k: m for k, m in self._mesh.items() if k not in names}
        return cut

    def render(
        self,
        out: Path,
        *,
        position: tuple,
        focal: tuple,
        up: tuple = UP_CLOCK,
        hide: tuple[str, ...] = (),
        only: tuple[str, ...] | None = None,
        explode: float = 0.0,                # facteur applique a Part.explode
        keep: tuple | list | None = None,    # (normale, origine), ou liste : garde le cote pointe par chaque normale
        size: tuple[int, int] = (2000, 1500),
        parallel_scale: float | None = None, # demi-hauteur visible (mm) en projection parallele
        zoom: float = 1.0,
        opacity: dict[str, float] | None = None,
        shift: dict[str, float] | None = None,   # decalage en profondeur (mm) de certaines pieces
        tint: dict[str, tuple] | None = None,    # couleur de remplacement de certaines pieces
        edges: bool = True,
        labels: list[tuple[str, tuple]] | None = None,   # (texte, point monde)
        font_size: int = 26,
    ) -> Path:
        pl = pv.Plotter(off_screen=True, window_size=list(size), lighting="three lights")
        pl.set_background(BACKGROUND)
        opacity = opacity or {}
        if opacity:
            # pieces translucides : sans "depth peeling" les faces avant / arriere d'une
            # piece mince se melangent dans le desordre (facettes visibles)
            pl.enable_depth_peeling(number_of_peels=8, occlusion_ratio=0.0)
        for name, part in self.parts.items():
            if name in hide or (only is not None and name not in only):
                continue
            mesh = self.mesh(name)
            if keep is not None:
                for n_cut, (normal, origin) in enumerate(keep if isinstance(keep, list) else [keep]):
                    try:
                        mesh = mesh.clip_closed_surface(normal=normal, origin=origin)
                    except Exception as err:
                        if n_cut == 0:          # le premier plan est celui de la figure, les suivants sont caches
                            print(f"  ATTENTION {Path(out).name} : coupe de {name} non bouchee ({err})")
                        mesh = mesh.clip(normal=normal, origin=origin, invert=False)
                    if mesh.n_points == 0 or mesh.n_cells == 0:
                        break
                if mesh.n_points == 0 or mesh.n_cells == 0:
                    continue
            dy = part.explode * explode + (shift or {}).get(name, 0.0)
            if dy:
                mesh = mesh.translate((0.0, dy, 0.0), inplace=False)
            shaded = mesh.compute_normals(split_vertices=True, feature_angle=35.0, auto_orient_normals=False)
            coats = [(shaded, (tint or {}).get(name, part.color))]
            if part.lacquer:
                shaded = shaded.triangulate()          # la coupe laisse des polygones
                corners = shaded.points[shaded.faces.reshape(-1, 4)[:, 1:]] - (0.0, dy, 0.0)
                white = part.lacquer(corners.min(1), corners.max(1), 0.01)
                coats = [(shaded.extract_cells(np.nonzero(w)[0]), c) for w, c in ((~white, coats[0][1]), (white, C_LACQUER)) if w.any()]
            for piece, color in coats:
                pl.add_mesh(
                    piece,
                    color=color,
                    smooth_shading=True,
                    opacity=opacity.get(name, 1.0),
                    ambient=0.30,
                    diffuse=0.75,
                    specular=0.10,
                    specular_power=18,
                )
            if edges:
                fe = mesh.extract_feature_edges(
                    feature_angle=35.0, boundary_edges=True, non_manifold_edges=False, manifold_edges=False
                )
                if fe.n_points:
                    dark = max(part.color) < 0.15
                    pl.add_mesh(fe, color=EDGE_ON_BLACK if dark else EDGE_COLOR, line_width=1.0, opacity=1.0 if dark else 0.6)
        if labels:
            pl.add_point_labels(
                np.array([pt for _, pt in labels], dtype=float), [txt for txt, _ in labels],
                font_size=font_size, text_color="black", shape="rounded_rect", shape_color="white",
                shape_opacity=0.88, show_points=False, always_visible=True, margin=5, bold=False,
            )
        pl.camera.position = position
        pl.camera.focal_point = focal
        pl.camera.up = up
        if parallel_scale is not None:
            pl.enable_parallel_projection()
            pl.camera.parallel_scale = parallel_scale
            pl.reset_camera_clipping_range()
        else:
            pl.camera.view_angle = 26.0
            pl.reset_camera()
            pl.camera.zoom(zoom)
        pl.enable_anti_aliasing("ssaa")
        out = Path(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        img = pl.screenshot(None, return_img=True)
        pl.close()
        _save_png(img, out)
        return out


def sheets_view(D: Design, out: Path) -> Path:
    """Les quatre plaques de MDF a decouper, a plat et vues de face : chaque piece a sa couleur."""
    from build123d import Pos, extrude

    from . import parts as pm
    from . import profiles

    L, s, fw, full = D.layers, D.size, D.p.body.frame_w, profiles.sheet_size(D)
    dx, dy = full + 25.0, full + 22.0            # pas entre deux plaques : place du titre au-dessus de chacune
    groups = {}

    def lay(name, sketch, color, col, row):
        solid = pm.at_depth(0.0) * extrude(Pos(col * dx, row * dy) * sketch, amount=1.0)
        groups[name] = Part(name, solid, color, "sheet")

    for col, layer in enumerate(("L1", "L2")):
        panel = {"L1": profiles.panel_L1, "L2": profiles.panel_L2}[layer]
        lay(f"cadre_{layer}", profiles.frame(D), pm.C_MDF_BODY, col, 0)
        lay(f"bloc_{layer}", panel(D), pm.C_MDF, col, 0)
        lay(f"equerre_{layer}", profiles.half_on_sheet(D), pm.C_MDF_L4, col, 0)
    lay("L4", profiles.plate_L4(D), pm.C_MDF_L4, 0, 1)
    lay("fond", profiles.back_panel(D), pm.C_MDF_BACK, 1, 1)
    at = lambda col, row, x, y: (col * dx + x, 5.0, row * dy + y)         # coin bas gauche d'une legende
    labels = []
    for col, layer in enumerate(("L1", "L2")):
        labels += [(f"plaque {col + 1} : MDF {L[layer].t:g}, {full:g} x {full:g}", at(col, 0, 0.0, s - full - 3.0)),
                   (f"panneau {layer} du bloc", at(col, 0, 80.0, s - 55.0)), (f"couronne {layer}", at(col, 0, 40.0, s)),
                   ("equerre L3", at(col, 0, s - 90.0, s - full + fw))]
    labels += [(f"plaque 3 : L4, MDF {L['L4'].t:g}", at(0, 1, fw, fw - 3.0)), (f"plaque 4 : fond, MDF {D.p.back_panel.t:g}", at(1, 1, 0.0, -3.0))]
    x0, x1, y0, y1 = -12.0, dx + full + 12.0, s - full - 24.0, dy + s + 12.0
    cx, cy, h = (x0 + x1) / 2, (y0 + y1) / 2, y1 - y0
    return Scene(groups).render(out, position=(cx, 900.0, cy), focal=(cx, 0.0, cy), up=UP_CLOCK, size=(2000, round(2000 * h / (x1 - x0))),
                                parallel_scale=h / 2, labels=labels, font_size=24)


# ------------------------------------------------------------- vues standard
def _cam(direction, focal, dist: float = 1200.0):
    v = np.array(direction, dtype=float)
    v = v / np.linalg.norm(v) * dist
    return dict(position=tuple(np.array(focal) + v), focal=tuple(focal))


def standard_views(scene: Scene, D: Design, outdir: Path, only: tuple[str, ...] = ()) -> list[Path]:
    """Toutes les vues de docs/renders ; purge les images qui ne sont plus produites.

    ``only`` : debuts de noms des seules vues a refaire (ex. ("05", "13")), sans purge.
    """
    outdir = Path(outdir)
    s = D.size
    mid = (s / 2, -D.body_t / 2, s / 2)
    P = scene.parts
    group = lambda *names: tuple(k for k, v in P.items() if v.group in names)
    bracket, screw = group("bracket"), ("vis_de_retenue",)
    facade = group("facade")
    i = D.p.interfaces
    f, L, Q, wb, blk, bp, pm = D.p.facade, D.layers, D.panels, D.p.wall_bracket, D.p.block, D.p.back_panel, D.p.pcb.main
    b, hg, k, mag = i.buttons, i.hang, D.hang, D.p.magnets
    n_screws = len(D.block_screws)
    done = []

    def r(name, bite=False, **kw):
        """Rend une vue ; ``bite`` : L4 et le fond sont creuses a la forme des 16 vis."""
        if not only or name.startswith(tuple(only)):
            done.append((scene.carved(("L4_corps", "fond"), "vis_bloc") if bite else scene).render(outdir / name, **kw))

    def back_pt(x, y, z=0.0):
        """Point monde a la hauteur z au-dessus du dos de la carte (z croit vers le mur)."""
        return (x, D.d_pcb_back - z, y)

    # ------------------------------------------------------- vues d'ensemble
    r("01_avant.png", **_cam((0.2, 1.0, -0.16), mid), hide=bracket + screw, zoom=1.25)      # presque de face : on voit le film au fond des lettres
    r("02_arriere.png", **_cam((-0.45, -1.0, -0.35), mid), hide=bracket, zoom=1.25)
    r("03_arriere_support.png", **_cam((-0.55, -1.0, -0.4), mid), zoom=1.25)
    # facade retiree : film diffusant (translucide), entier, colle sur le bloc par-dessus les 16 vis et
    # les 8 aimants, bloc dans son cadre (le film est avance de 0.4 mm : sa face arriere, confondue avec la face avant
    # du bloc, scintillerait a travers la face avant translucide)
    r("04_facade_retiree.png", **_cam((0.45, 1.0, -0.35), mid), hide=bracket + screw + facade, zoom=1.25,
      opacity={"diffuseur": 0.45}, shift={"diffuseur": 0.4})
    # eclate, de l'arriere vers l'avant : support mural, vis d'accroche, fond, cabochons, plaque L4, ecrou de
    # l'accroche, couronnes du cadre, carte unique, bloc, aimants, vis, film, facade
    k_x = 2.2

    def layer_pt(part, dz=-14.0, near=False):
        """Point au-dessus de l'angle haut d'une piece a sa position eclatee (angle gauche, le
        plus loin de la camera, ou angle droit si ``near``)."""
        bb = P[part].shape.bounding_box()
        return (bb.max.X if near else bb.min.X, bb.max.Y + k_x * P[part].explode, bb.min.Z + dz)

    r("05_eclate.png", **_cam((1.0, 0.42, -0.42), (s / 2, 10.0, s / 2), dist=1500), explode=k_x,
      size=(2400, 1600), zoom=1.12, font_size=21, labels=[
          ("facade", layer_pt("facade")), ("film diffusant", layer_pt("diffuseur", -40.0)), (f"{n_screws} vis a bois {blk.screw_d:g} x {blk.screw_len:g}", layer_pt("vis_bloc", -16.0)),
          ("bloc lumiere", layer_pt("L1_bloc")), ("carte unique", layer_pt("pcb_principal", -36.0)),
          (f"{len(mag.positions)} aimants d{mag.d:g} x {mag.t:g}", (372.0, k_x * P["aimants"].explode, 474.0)),
          (f"ecrou M{hg.screw_d:g}", (hg.x - 6.0, D.d_pcb_back + k_x * P["ecrou_de_retenue"].explode, hg.y + 26.0)),
          (f"corps : cadre {' + '.join(f'{c.t:g}' for c in D.crowns.values())}", layer_pt("L2_cadre", -36.0)),
          ("corps : cale de fond L4 (dans le cadre)", layer_pt("L4_corps", -9.0, near=True)),
          ("corps : fond", layer_pt("fond", -9.0, near=True)),
          ("support mural", layer_pt("support_mural", -9.0, near=True))])
    # corps pret a recevoir la carte, vu de l'avant : la plaque L4 au fond du cadre, ses evidements et
    # ses 16 avant-trous, l'ecrou de l'accroche murale et les cabochons
    p_in = min(D.inner_screws, key=lambda p: (p[1], p[0]))
    r("06_corps_avant.png", **_cam((0.3, 1.0, -0.25), mid),
      only=group("body") + ("ecrou_de_retenue", "cabochons"), zoom=1.25,
      labels=[(f"cale de fond L4, MDF {L['L4'].t:g}, collee dans le cadre, evidee au droit des composants", back_pt(p_in[0] - 72.0, p_in[1] + 50.0)),
              (f"{n_screws} avant-trous d{blk.screw_pilot_d:g} pour les vis", back_pt(p_in[0] + 7.0, p_in[1] + 3.0)),
              (f"ecrou M{hg.screw_d:g} de l'accroche murale, contre le fond", back_pt(hg.x + 8.0, hg.y)),
              ("cabochons", back_pt(b.x[0] + 12.0, b.y + 4.0)),
              ("lumiere USB-C, trous BOOT / RESET", back_pt(i.usb.x - 58.0, i.usb.y - 11.0)),
              (f"capteur (trou d{i.als.hole_d:g})", back_pt(i.als.x + 8.0, i.als.y - 4.0))], font_size=22)
    # bloc, carte et vis vus de l'arriere : la carte est simplement plaquee contre le bloc, les
    # pointes des 16 vis depassent (elles se prennent dans la plaque L4, puis dans le fond)
    esp, bat, rim_r = i.esp, i.battery, min(D.rim_screws, key=lambda p: (p[0], abs(p[1] - s / 2)))
    r("07_bloc_arriere.png", **_cam((-0.3, -1.0, -0.25), mid), only=group("block", "pcb") + ("vis_bloc",), zoom=1.25,
      font_size=21, labels=[
          ("capteur de lumiere VEML7700", back_pt(i.als.x - 8.0, i.als.y)),
          ("USB-C ; RESET et BOOT dessous", back_pt(i.usb.x - 11.0, i.usb.y - 9.0)),
          ("pile CR1220", back_pt(bat.x - 13.0, bat.y - 10.0)),
          ("4 poussoirs", back_pt(b.x[3] - 9.0, b.y)),
          ("ESP32-S3, antenne au-dessus de la decoupe", back_pt(esp.x - 26.0, esp.y_antenna_end + 9.0)),
          (f"pointe de vis (x{n_screws})", back_pt(rim_r[0] - 5.0, rim_r[1] + 6.0))])
    # detail du dos : USB-C, les deux trous d'epingle alignes dessous, cabochons et reperes
    foc = (i.usb.x + 6.0, D.d_panel_out, (i.usb.y + b.y) / 2 + 6.0)
    out_pt = lambda x, y: (x, D.d_panel_out - 0.5, y)
    r("08_detail_arriere.png", **_cam((-0.30, -1.0, -0.40), foc, dist=600), hide=bracket + screw,
      size=(2000, 1500), parallel_scale=58.0, font_size=24, labels=[
          ("USB-C", out_pt(i.usb.x - 9.0, i.usb.y)),
          (f"trous d'epingle d{i.service.hole_d:g} : RESET, BOOT", out_pt(i.service.boot[0] - 5.0, i.service.boot[1])),
          (f"cabochons imprimes d{b.cap_d:g} : luminosite, 1 min, 5 min, 60 min", out_pt(b.x[0] + 4.0, b.y - 10.0))])

    # ------------------------------------------------------------- coupes
    # Facade en haut, mur en bas. Chaque coupe est un plan vertical passant par ``origin``
    # (x, y horloge) et dirige par ``u`` ; l'abscisse ``a`` de la figure court le long de u.
    # On ne garde qu'une tranche derriere le plan (un demi-puits + 2 mm) : ce qui est plus loin
    # (composants d'une autre rangee) brouillerait la lecture des evidements derriere la carte.
    d_top = D.d_facade_back + f.t
    AX, AY = (0.0, 1.0), (1.0, 0.0)          # coupe "x = cste" (abscisse = y) / "y = cste" (abscisse = x)
    slab = D.p.grid.well_d / 2 + 2.0
    film_tint = {"diffuseur": (0.45, 0.72, 0.92)}     # blanc sur fond blanc, il ne se verrait pas

    def section(name, origin, u, a0, a1, d_low, labels, hide=bracket, slab=slab, bite=False):
        """Coupe cadree sur a0..a1 et d_low..d_top, limitee a une tranche de ``slab`` mm.

        ``labels`` : (texte, abscisse, d, ancrage) avec ancrage "g" (texte a
        droite du point) ou "c" (texte centre sur le point).
        """
        ux, uy = u
        n = (uy, 0.0, -ux)                         # normale : on garde le cote qu'elle designe
        d_hi = d_top + 1.5
        w_px = 2400
        h_px = int(round(w_px * (d_hi - d_low) / (a1 - a0)))
        char_mm = 13.5 * (a1 - a0) / w_px          # largeur moyenne d'un caractere
        dm, am = (d_hi + d_low) / 2, (a0 + a1) / 2

        def world(a, d, back=0.0):
            """Point (a, d) du plan de coupe, recule de ``back`` vers la camera."""
            return (origin[0] + a * ux - back * n[0], d, origin[1] + a * uy - back * n[2])

        shift = lambda txt, anchor: len(txt) * char_mm / 2 if anchor == "c" else 0.0
        pts = [(txt, world(a - shift(txt, anchor), d, 0.01)) for txt, a, d, anchor in labels]
        far = ((-n[0], 0.0, -n[2]), world(0.0, 0.0, -slab))
        r(name, bite, position=world(am, dm, 600.0), focal=world(am, dm), up=UP_FRONT, keep=[(n, world(0.0, 0.0)), far], hide=hide,
          size=(w_px, h_px), parallel_scale=(d_hi - d_low) / 2, labels=pts, tint=film_tint)

    mid2 = lambda a, c: (a + c) / 2
    d_f = mid2(d_top, D.d_facade_back)
    d_l1, d_l2 = mid2(Q["L1"].d_front, Q["L1"].d_back), mid2(Q["L2"].d_front, Q["L2"].d_back)
    d_l4, d_bp = mid2(L["L4"].d_front, L["L4"].d_back), mid2(D.d_panel_in, D.d_panel_out)
    pcb_mid = mid2(D.d_pcb_front, D.d_pcb_back)
    below = D.d_panel_out - 2.4

    def stack_labels(a, a_l4=None):
        """Legende de l'empilement, alignee sur chaque couche (``a_l4`` : abscisse de celle de la
        plaque L4, quand un evidement se trouve au droit des autres)."""
        return [
            (f"facade {f.t:g}", a, d_f, "g"),
            (f"panneau L1 MDF {Q['L1'].t:g}", a, d_l1, "g"),
            (f"panneau L2 MDF {Q['L2'].t:g}", a, d_l2, "g"),
            (f"plaque L4 MDF {L['L4'].t:g}", a if a_l4 is None else a_l4, d_l4, "g"),
            (f"fond MDF {bp.t:g}", a, d_bp, "g"),
        ]

    # capteur de lumiere et accroche murale (ecrou, vis, support), sur l'axe vertical
    ya, yb = 90.0, 170.0
    d_wall = D.d_panel_out - wb.t
    section("09_coupe_accroche.png", (s / 2, 0.0), AX, ya, yb, d_wall - 8.5, stack_labels(ya + 0.8, yb - 17.5) + [
        (f"carte {pm.t:g}", yb - 8.0, pcb_mid, "g"),
        (f"LED {D.p.leds.type.split('-')[0]}", D.row_y(1) + 3.6, D.d_pcb_front + 4.0, "g"),
        (f"capteur VEML7700 sous un trou d{i.als.hole_d:g}", i.als.y, below - 0.6, "c"),
        ("support mural", wb.y + 0.4, d_wall + 6.0, "g"),
        (f"plaque {wb.keyhole_plate_t:g}", hg.y + wb.keyhole_slot_d / 2 + 0.8, D.d_panel_out - wb.keyhole_plate_t / 2, "g"),
        (f"ecrou M{hg.screw_d:g} bas emmanche dans L4, en appui sur le fond : la vis le tire vers le mur", hg.y, d_wall - 2.6, "c"),
        (f"vis M{hg.screw_d:g} x {hg.screw_len:g} : {k.engaged:.1f} mm en prise, bout a {k.z_tip:.1f} mm de la carte", hg.y, d_wall - 5.8, "c"),
    ], hide=())
    # USB-C sur l'axe vertical (le poussoir RESET et son trou d'epingle sont juste derriere le plan)
    section("10_coupe_usb.png", (i.usb.x, 0.0), AX, i.usb.y - 30.0, i.usb.y + 30.0, D.d_panel_out - 7.5,
            stack_labels(i.usb.y - 29.0) + [
        (f"USB-C vertical 16 br., embouchure {i.usb.height - D.panel_out_height:g} mm au-dela du fond, grand axe horizontal", i.usb.y, below, "c"),
        (f"lumiere du fond {i.usb.panel_slot[1]:g} x {i.usb.panel_slot[0]:g} ; pattes de {D.USB_LEG_LEN:g} mm (hors plan) noyees dans la carte",
         i.usb.y, below - 3.4, "c"),
        (f"carte {pm.t:g}", i.usb.y + 21.0, pcb_mid, "g"),
        ("RESET (derriere le plan)", i.service.reset[1] + 3.6, D.d_pcb_back - 1.9, "g"),
    ])
    section("11_coupe_bouton.png", (b.x[1], 0.0), AX, b.y - 22.0, b.y + 22.0, D.d_panel_out - 6.5,
            stack_labels(b.y - 21.3) + [
        (f"cabochon imprime d{b.cap_d:g}, collerette d{b.flange_d:g} retenue par le fond", b.y, below, "c"),
        (f"poussoir {b.body[0]:g} x {b.body[1]:g} x {b.height:g}, depassement du cabochon {b.cap_proud:g}", b.y, below - 2.6, "c"),
        (f"carte {pm.t:g}", b.y + 12.0, pcb_mid, "g"),
    ])
    # trou d'epingle BOOT : plan x = cste passant par le poussoir (il coupe aussi le bord de l'USB-C)
    boot = tuple(i.service.boot)
    section("12_coupe_trou_epingle.png", (boot[0], 0.0), AX, boot[1] - 22.0, boot[1] + 22.0, D.d_panel_out - 6.5,
            stack_labels(boot[1] - 21.3) + [
        (f"trou d'epingle d{i.service.hole_d:g} sous le port USB : poussoir BOOT a {D.panel_out_height - i.service.switch_h:.1f} mm de profondeur",
         boot[1], below, "c"),
        ("a gauche : l'USB-C, coupe pres du bord de sa coque", boot[1], below - 2.6, "c"),
        (f"carte {pm.t:g}", boot[1] + 12.0, pcb_mid, "g"),
    ], slab=slab + min(abs(D.col_x(c) - boot[0]) for c in range(D.p.grid.cols)))   # plan hors de l'axe des puits
    # une vis du pourtour (milieu du cote gauche) : cadre, bloc, carte, plaque L4, fond
    rim = min(D.rim_screws, key=lambda p: (abs(p[1] - s / 2), p[0]))
    m_side = min(mag.positions, key=lambda p: (abs(p[1] - s / 2), p[0]))         # l'aimant voisin est dans le meme plan
    d_mag = D.d_magnet_front - mag.t / 2
    section("13_coupe_vis_pourtour.png", (0.0, rim[1]), AY, -2.0, 68.0, D.d_panel_out - 9.0, [
        *[(f"cadre {c.id} MDF {c.t:g}", 0.4, mid2(c.d_front, c.d_back), "g") for c in D.crowns.values()],
        (f"facade {f.t:g}", 0.4, d_f, "g"),
        (f"panneau L1 MDF {Q['L1'].t:g}", 56.5, d_l1, "g"),
        (f"panneau L2 MDF {Q['L2'].t:g}", 56.5, d_l2, "g"),
        (f"carte {pm.t:g}", 56.5, pcb_mid, "g"),
        (f"cale de fond L4 MDF {L['L4'].t:g}", 51.0, d_l4, "g"),
        (f"fond MDF {bp.t:g}", 0.4, d_bp, "g"),
        (f"aimant d{mag.d:g} x {mag.t:g}", m_side[0], d_mag, "c"),
        (f"vis a bois {blk.screw_d:g} x {blk.screw_len:g} : tete fraisee dans L1, prise dans L4, pointe de {D.tip_in_back:.1f} mm dans le fond", 0.4, below, "g"),
        (f"trous laser d{blk.screw_clear_d:g} dans L1 et L2, d{blk.screw_pilot_d:g} dans L4, rien dans le fond ; fraisure a la main", 0.4, below - 2.3, "g"),
        (f"film de {f.diffuser_t:g} (bleu) sans trou, devant la vis et l'aimant ; {D.magnet_glue_t:g} mm d'epoxy derriere l'aimant ; "
         f"pastille d{mag.steel_d:g} x {mag.steel_t:g} collee a la facade", 0.4, below - 4.6, "g"),
    ], hide=bracket + screw, bite=True)
    # une vis entre les puits : plan diagonal passant par la vis et par deux puits voisins
    px, py = p_in
    diag = math.hypot(D.pitch_x, D.pitch_y)
    u_d = (D.pitch_x / diag, D.pitch_y / diag)
    section("14_coupe_vis_interieure.png", (px, py), u_d, -45.0, 45.0, D.d_panel_out - 9.0, [
        (f"facade {f.t:g}", -44.2, d_f, "g"),
        (f"panneau L1 MDF {Q['L1'].t:g}", -44.2, d_l1, "g"),
        (f"panneau L2 MDF {Q['L2'].t:g}", -44.2, d_l2, "g"),
        (f"plaque L4 MDF {L['L4'].t:g}", -44.2, d_l4, "g"),
        (f"fond MDF {bp.t:g}", -44.2, d_bp, "g"),
        (f"carte {pm.t:g}", 35.0, pcb_mid, "g"),
        ("LED", diag / 2 + 3.4, D.d_pcb_front + 3.0, "g"),
        ("vis entre quatre puits (coupe en diagonale) : meme montage, la carte est serree entre le bloc et la cale L4", 0.0, below, "c"),
        (f"trou d{pm.screw_hole_d:g} dans la carte, avant-trou d{blk.screw_pilot_d:g} dans L4, pointe de {D.tip_in_back:.1f} mm dans le fond", 0.0, below - 3.4, "c"),
    ], hide=bracket + screw, bite=True)
    # pile : le clip est plus haut que la plaque L4, le fond est creuse de l'interieur
    section("15_coupe_pile.png", (bat.x, 0.0), AX, bat.y - 22.0, bat.y + 22.0, D.d_panel_out - 6.5, stack_labels(bat.y - 21.3) + [
        (f"clip de pile de {bat.body[2]:g} mm pour {D.back_gap:g} mm derriere la carte", bat.y, below, "c"),
        (f"fond creuse de {bat.fond_recess:g} mm de l'interieur, dans l'evidement de la pile : il en reste {bp.t - bat.fond_recess:g}", bat.y, below - 2.6, "c"),
        (f"carte {pm.t:g}", bat.y + 12.0, pcb_mid, "g"),
    ])

    # les quatre plaques de MDF a decouper, vues de face
    if not only or "16_plaques.png".startswith(tuple(only)):
        done.append(sheets_view(D, outdir / "16_plaques.png"))

    if only:
        return done
    for old in outdir.glob("*.png"):
        if old not in done:
            old.unlink()
    return done
