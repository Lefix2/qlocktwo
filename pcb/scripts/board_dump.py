"""Instantane JSON d'une carte KiCad (lecture seule).

A lancer avec le Python fourni par KiCad (module pcbnew) :

    "C:\\Program Files\\KiCad\\10.0\\bin\\python.exe" board_dump.py carte.kicad_pcb sortie.json [--fills]

Le JSON liste empreintes (pastilles, cours), pistes, vias, zones et dessins. Il
sert d'entree a main_layout.py, qui calcule et verifie placement et routage.
Avec --fills, il contient aussi les ilots de cuivre calcules par KiCad pour
chaque zone (carte enregistree apres remplissage), pour les comparer a la
simulation de layoutlib. La carte n'est jamais modifiee par ce script.
"""
import sys, json
import pcbnew

path, out = sys.argv[1], sys.argv[2]
b = pcbnew.LoadBoard(path)
mm = pcbnew.ToMM


def r(v):
    return round(mm(v), 4)


def lset(ls):
    return [b.GetLayerName(l) for l in ls.Seq()]


data = {"footprints": [], "tracks": [], "vias": [], "zones": [], "drawings": [], "nets": []}
for f in b.GetFootprints():
    p = f.GetPosition()
    bb = f.GetBoundingBox(False)
    fp = {
        "ref": f.GetReference(), "value": f.GetValue(), "fpid": str(f.GetFPID().GetUniStringLibId()),
        "x": r(p.x), "y": r(p.y), "rot": round(f.GetOrientationDegrees(), 3),
        "layer": b.GetLayerName(f.GetLayer()), "uuid": f.m_Uuid.AsString(),
        "bbox": [r(bb.GetLeft()), r(bb.GetTop()), r(bb.GetRight()), r(bb.GetBottom())],
        "path": f.GetPath().AsString(),
        "pads": [],
    }
    try:
        cy = f.GetCourtyard(f.GetLayer() == pcbnew.F_Cu and pcbnew.F_CrtYd or pcbnew.B_CrtYd)
        cb = cy.BBox()
        fp["courtyard"] = [r(cb.GetLeft()), r(cb.GetTop()), r(cb.GetRight()), r(cb.GetBottom())] if cy.OutlineCount() else None
        fp["courtyard_poly"] = [[[r(cy.Outline(i).CPoint(k).x), r(cy.Outline(i).CPoint(k).y)] for k in range(cy.Outline(i).PointCount())] for i in range(cy.OutlineCount())]
    except Exception:
        fp["courtyard"] = None
    fzc = int(f.GetLocalZoneConnection())
    for pad in f.Pads():
        pp = pad.GetPosition()
        try:
            sz = pad.GetSize(pcbnew.F_Cu)
        except TypeError:
            sz = pad.GetSize()
        pb = pad.GetBoundingBox()
        try:
            rr = float(pad.GetRoundRectRadiusRatio(pcbnew.F_Cu))
        except TypeError:
            rr = float(pad.GetRoundRectRadiusRatio())
        try:
            off = pad.GetOffset(pcbnew.F_Cu)
        except TypeError:
            off = pad.GetOffset()
        zc = int(pad.GetLocalZoneConnection())
        fp["pads"].append({
            "num": pad.GetNumber(), "net": pad.GetNetname(), "x": r(pp.x), "y": r(pp.y),
            "w": r(sz.x), "h": r(sz.y), "rot": round(pad.GetOrientationDegrees(), 3),
            "drill": r(pad.GetDrillSize().x), "drill_y": r(pad.GetDrillSize().y),
            "layers": [l for l in lset(pad.GetLayerSet()) if l.endswith('.Cu')],
            "bbox": [r(pb.GetLeft()), r(pb.GetTop()), r(pb.GetRight()), r(pb.GetBottom())],
            "attr": int(pad.GetAttribute()), "shape": int(pad.GetShape(pcbnew.F_Cu)),
            "rr": round(rr, 4), "ox": r(off.x), "oy": r(off.y),
            # raccordement aux zones : celui de la pastille, sinon de l'empreinte (-1 = celui de la zone)
            "zone_conn": zc if zc != -1 else fzc,
            "spoke_angle": round(pad.GetThermalSpokeAngle().AsDegrees(), 2),
        })
    data["footprints"].append(fp)
for t in b.GetTracks():
    cls = t.GetClass()
    if cls == 'PCB_VIA':
        p = t.GetPosition()
        try:
            w = t.GetWidth(pcbnew.F_Cu)
        except TypeError:
            w = t.GetWidth()
        data["vias"].append({"uuid": t.m_Uuid.AsString(), "net": t.GetNetname(), "x": r(p.x), "y": r(p.y), "d": r(w), "drill": r(t.GetDrillValue())})
    else:
        s, e = t.GetStart(), t.GetEnd()
        data["tracks"].append({"uuid": t.m_Uuid.AsString(), "net": t.GetNetname(), "layer": b.GetLayerName(t.GetLayer()),
                               "x1": r(s.x), "y1": r(s.y), "x2": r(e.x), "y2": r(e.y), "w": r(t.GetWidth()), "cls": cls})
for z in b.Zones():
    o = z.Outline()
    polys = []
    for i in range(o.OutlineCount()):
        ol = o.Outline(i)
        polys.append([[r(ol.CPoint(k).x), r(ol.CPoint(k).y)] for k in range(ol.PointCount())])
    try:
        clr = r(z.GetLocalClearance().value()) if z.GetLocalClearance().has_value() else None
    except Exception:
        clr = None
    data["zones"].append({
        "uuid": z.m_Uuid.AsString(), "net": z.GetNetname(), "layers": lset(z.GetLayerSet()), "prio": z.GetAssignedPriority(),
        "name": z.GetZoneName(), "is_rule_area": bool(z.GetIsRuleArea()), "outline": polys, "clearance": clr,
        "minw": r(z.GetMinThickness()), "thermal_gap": r(z.GetThermalReliefGap()), "thermal_spoke": r(z.GetThermalReliefSpokeWidth()),
        "pad_conn": int(z.GetPadConnection()), "filled": bool(z.IsFilled()),
        "island_mode": int(z.GetIslandRemovalMode()),
    })
for d in b.GetDrawings():
    item = {"cls": d.GetClass(), "layer": b.GetLayerName(d.GetLayer()), "uuid": d.m_Uuid.AsString()}
    if d.GetClass() == 'PCB_SHAPE':
        item["shape"] = d.ShowShape()
        s, e = d.GetStart(), d.GetEnd()
        item.update({"x1": r(s.x), "y1": r(s.y), "x2": r(e.x), "y2": r(e.y), "w": r(d.GetWidth())})
        if d.GetShape() == pcbnew.SHAPE_T_ARC:
            c = d.GetCenter(); m = d.GetArcMid()
            item.update({"cx": r(c.x), "cy": r(c.y), "mx": r(m.x), "my": r(m.y)})
        if d.GetShape() == pcbnew.SHAPE_T_CIRCLE:
            c = d.GetCenter()
            item.update({"cx": r(c.x), "cy": r(c.y), "radius": r(d.GetRadius())})
    elif d.GetClass() in ('PCB_TEXT', 'PCB_TEXTBOX'):
        p = d.GetPosition()
        item.update({"text": d.GetText(), "x": r(p.x), "y": r(p.y)})
    data["drawings"].append(item)
for name, net in b.GetNetsByName().items():
    data["nets"].append({"name": str(name), "code": net.GetNetCode(), "class": net.GetNetClassName()})
ds = b.GetDesignSettings()
data["rules"] = {
    "min_clearance": r(ds.m_MinClearance), "min_track": r(ds.m_TrackMinWidth), "min_via": r(ds.m_ViasMinSize),
    "min_via_annulus": r(ds.m_ViasMinAnnularWidth), "min_hole": r(ds.m_MinThroughDrill),
    "hole_clearance": r(ds.m_HoleClearance), "hole_to_hole": r(ds.m_HoleToHoleMin), "edge_clearance": r(ds.m_CopperEdgeClearance),
    "thickness": r(ds.GetBoardThickness()), "copper_layers": b.GetCopperLayerCount(),
    "min_spokes": int(ds.m_MinResolvedSpokes),
}
# remplissage reel des zones (ilots calcules par KiCad), pour comparaison avec la simulation
if '--fills' in sys.argv:
    data["fills"] = []
    for z in b.Zones():
        for layer in z.GetLayerSet().Seq():
            ps = z.GetFilledPolysList(layer)
            for i in range(ps.OutlineCount()):
                ol = ps.Outline(i)
                pts = [[r(ol.CPoint(k).x), r(ol.CPoint(k).y)] for k in range(ol.PointCount())]
                holes = [[[r(ps.Hole(i, h).CPoint(k).x), r(ps.Hole(i, h).CPoint(k).y)]
                          for k in range(ps.Hole(i, h).PointCount())] for h in range(ps.HoleCount(i))]
                data["fills"].append({"net": z.GetNetname(), "layer": b.GetLayerName(layer), "name": z.GetZoneName(),
                                      "pts": pts, "holes": holes})
json.dump(data, open(out, 'w', encoding='utf-8'), indent=0)
print('footprints', len(data["footprints"]), 'tracks', len(data["tracks"]), 'vias', len(data["vias"]), 'zones', len(data["zones"]), 'drawings', len(data["drawings"]), 'nets', len(data["nets"]))
print('rules', data["rules"])
