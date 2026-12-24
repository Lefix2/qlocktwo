"""Plan de placement et de routage de la carte principale (carte unique de 418 x 418 mm).

La matrice de 110 LED (face avant) est reprise telle quelle du v1.0 ; ce script
decrit tout ce qui a ete ajoute : positions des composants, pistes, vias et
zones. Il sert de reference lisible et de controle :

    python board_dump.py ../main/qlocktwo_main.kicad_pcb build/board.json --fills   (Python de KiCad)
    uv run --no-project --with shapely --with matplotlib python main_layout.py build/board.json check
    ... main_layout.py build/board.json render [vue ...] [--masse]   vues PNG dans build/
    ... main_layout.py build/board.json emit                 placements.json / routes.json dans build/
    ... main_layout.py build/board.json verify               la carte contient-elle tout le plan ?
    ... main_layout.py build/board.json fills                plans de cuivre simules / calcules par KiCad

Coordonnees KiCad en mm (= repere horloge de common/design.toml + (-20, -22)).
Les positions imposees par la mecanique (USB-C, boutons, poussoirs BOOT / RESET,
capteur, pile, ESP32, LED des minutes, 16 trous de vis) viennent de
common/design.toml ; la commande check les controle.

Principe du routage : la face avant (F.Cu) porte le plan VDD et la chaine des
LED, la face arriere (B.Cu) le plan de masse VSS. Le routage ajoute au dos est
sur B.Cu, en une seule couche ; les croisements passent par un court pont sur
F.Cu, toujours entre deux rangees de LED (F.Cu ne peut pas traverser une
rangee). Comme chaque piste B.Cu entaille le plan de masse, des ponts de masse
(via - piste F.Cu - via) recousent le plan partout ou une piste l'a coupe :
voir « continuite du plan de masse » a la fin de route().

Dans la couronne exterieure (au-dela de la matrice), les longues liaisons sont
au contraire sur F.Cu, pour ne pas entailler le plan de masse : chaine des
quatre LED des minutes (D111..D114, aux angles) et lignes BOOT / RESET, qui
font le tour par la gauche et reviennent par l'entre-rangees 7-8, ouvert de ce
cote, jusqu'aux deux poussoirs places sous le port USB.
"""
import math
import pathlib
import sys
import tomllib

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from layoutlib import Board, ZC_FULL, cli, rot  # noqa: E402

DESIGN = tomllib.loads((HERE.parents[1] / 'common' / 'design.toml').read_text(encoding='utf-8'))
OFF = DESIGN['pcb']['main']['kicad_offset']

C = '/Controleur/'
J1X, J1Y = 205.0, 264.778        # J1 : entre les rangees 7 et 8, grand axe horizontal
JX, JY = 214.0, 264.778          # origine de la grappe d'alimentation (protection, fusible, interrupteur), a l'est de J1
SWY = 273.0                      # poussoirs BOOT / RESET, sous le port USB


def K(x, y):
    """Repere horloge (design.toml) -> repere KiCad."""
    return (round(x + OFF[0], 4), round(y + OFF[1], 4))


def U(dx, dy):
    """Point repere par rapport a l'origine de la grappe d'alimentation."""
    return (round(JX + dx, 4), round(JY + dy, 4))


def J(dx, dy):
    """Point repere par rapport au centre du connecteur USB-C (J1)."""
    return (round(J1X + dx, 4), round(J1Y + dy, 4))


U1Y = K(0, DESIGN['interfaces']['esp']['y_antenna_end'])[1] - 9.75      # origine de l'empreinte du module
DE = round(U1Y - 347.75, 4)


def E(x, y):
    """Point de la grappe du module ESP32. Coordonnees de reference : module a y = 347.75 ; toute
    la grappe suit quand design.toml deplace le module."""
    return (x, round(y + DE, 4))


def minute_leds():
    """{ref LED: (ref condensateur, x, y, rotation)} : les quatre LED d'angle, en moulin a vent
    (chacune tournee d'un quart de tour : sa sortie regarde la LED suivante)."""
    n, size = DESIGN['minutes']['inset'], DESIGN['body']['size']
    pos = {'TL': (n, n), 'TR': (size - n, n), 'BR': (size - n, size - n), 'BL': (n, size - n)}
    out = {}
    for k, (corner, r) in enumerate(zip(DESIGN['leds']['minutes_chain'], (270, 180, 90, 0))):
        assert corner == ('BL', 'TL', 'TR', 'BR')[k], corner
        out['D%d' % (111 + k)] = ('C%d' % (111 + k),) + K(*pos[corner]) + (r,)
    return out


# SKC6812RGBW : 1 = GND, 2 = DIN, 3 = VDD, 4 = DOUT. Les pistes, reprises du v1.0, arrivent en ces
# points de chaque plage (repere de l'empreinte), a 0.25 mm de son centre.
LED_ANCHOR = {'1': (2.45, 1.65), '2': (2.45, -1.65), '3': (-2.45, -1.65), '4': (-2.45, 1.65)}


def load(snapshot):
    # matrice_v1.json : cuivre de la matrice repris du v1.0 ; tout le reste vient de route()
    return Board(str(snapshot), base=str(HERE / 'matrice_v1.json'))


def place(b):
    P = b.put
    i = DESIGN['interfaces']
    P('J1', J1X, J1Y, 0)
    P('SW1', 235.0, 342.0, 90)
    for ref, x in (('SW2', 215.0), ('SW3', 195.0), ('SW4', 175.0)):
        P(ref, x, 342.0, 270)
    P('U1', *E(275.5, 347.75), 0)
    # 16 trous des vis du bloc (H1..H16)
    for n, (x, y) in enumerate(DESIGN['block']['screws'], 1):
        P('H%d' % n, *K(x, y), 0)
    # poussoirs BOOT (SW6) et RESET (SW5), sous le port USB : pastilles de signal au sud
    P('SW6', *K(*i['service']['boot']), 0)
    P('SW5', *K(*i['service']['reset']), 0)
    # USB / 5 V
    P('U2', *U(5.2, 1.2), 0)
    P('F1', *U(2.9, 8.5), 0)
    P('D201', *U(0.762, 12.822), 270)
    P('R1', *U(6.5, 4.0), 0)
    P('R3', *U(6.5, 5.1), 0)
    P('C201', *U(8.3, 4.62), 90)
    P('R4', *U(12.0, 4.0), 0)
    P('R2', *U(12.0, 5.1), 0)
    P('C202', *U(13.8, 4.48), 270)
    P('C203', *U(7.9, 9.75), 270)
    P('C204', *U(10.2, 9.75), 270)
    P('C205', *U(12.3, 9.28), 270)
    P('U3', *U(12.9, 13.6), 90)
    P('C208', *U(12.5, 11.3), 90)
    P('R7', *U(9.39, 13.2), 180)
    P('C207', *U(16.7, 12.0), 0)
    P('C209', 226.0, 258.5, 0)
    P('C210', 184.0, 258.5, 180)
    # ESP32
    P('U4', 246.5, 340.0, 0)
    P('C215', 242.75, 340.0, 180)
    P('C216', 250.3, 340.95, 0)
    P('R5', 244.4, 337.3, 0)
    P('R6', 246.6, 337.3, 0)
    P('C206', 245.5, 335.8, 90)
    P('R19', 243.2, 345.49, 270)
    P('C224', 245.0, 345.56, 90)
    P('R13', *E(259.0, 349.3), 90)
    P('R12', *E(257.0, 350.76), 270)
    P('C220', *E(255.0, 351.68), 270)
    P('TP6', *E(255.5, 349.0), 0)
    P('TP5', *E(259.3, 351.6), 0)
    P('TP1', 238.8, 339.6, 0)
    P('TP2', 250.8, 355.6, 0)
    P('C218', *E(264.2, 350.4), 270)
    P('C219', *E(266.6, 349.93), 270)
    P('R14', *E(285.2, 341.8), 0)
    P('D202', *E(287.9, 341.8), 180)
    P('R10', *E(286.0, 343.5), 180)
    P('R11', *E(284.0, 344.2), 270)
    P('TP3', *E(285.75, 345.4), 0)
    P('TP4', *E(288.4, 346.9), 0)
    # pile de sauvegarde de la RTC, a cote de l'ESP32
    P('BT1', *K(i['battery']['x'], i['battery']['y']), 0)
    # boutons 2..4 : tirage + anti-rebond sur la pastille signal (nord-ouest)
    for ref_r, ref_c, x in (('R20', 'C225', 215.0), ('R21', 'C226', 195.0), ('R22', 'C227', 175.0)):
        P(ref_r, x - 1.5, 337.69, 270)
        P(ref_c, x - 2.76, 339.2, 180)
    # angles de la matrice : tampon 5 V, resistances serie et condensateurs de reserve
    P('U5', 55.6, 68.5, 0)
    P('R9', 58.7, 67.55, 0)
    P('C217', 58.7, 69.6, 0)
    P('R8', 53.3, 70.9, 0)
    P('C213', 61.0, 52.2, 0)
    P('R23', 351.6, 58.2, 90)
    P('C212', 355.8, 58.4, 270)
    P('R24', 351.5, 341.3, 90)
    P('C214', 349.3, 352.883, 180)
    P('C211', 54.2, 346.4, 90)
    # LED des minutes, aux angles de la carte : meme motif que la matrice (condensateur a
    # 3.4 mm du centre, du cote des pastilles VDD / DIN)
    for led, (cap, x, y, r) in minute_leds().items():
        P(led, x, y, r)
        cx, cy = rot((0.0, -3.4), r)
        P(cap, round(x + cx, 4), round(y + cy, 4), (r + 180) % 360)
    # haut : RTC, capteur de lumiere
    P('U6', 246.0, 103.0, 0)
    P('R15', 242.0, 102.4, 0)
    P('C221', 243.75, 101.9, 90)
    P('C222', 246.93, 105.0, 0)
    P('U7', 205.0, 80.484, 180)
    P('C223', 205.63, 76.9, 90)
    P('R17', 204.37, 84.0, 180)
    P('R18', 206.27, 85.5, 0)
    return b


def route(b):
    T, V, P = b.track, b.via, b.P
    S = 0.2  # largeur signal
    VSS, VDD, VBUS, P5, V3 = 'VSS', 'VDD', 'VBUS', '+5V', '+3V3'

    def bridge(net, pts, w=0.4):
        """Pont sur F.Cu entre deux vias (croisement d'une piste B.Cu)."""
        V(net, *pts[0])
        V(net, *pts[-1])
        T(net, 'F.Cu', w, pts)

    # ================================================================ USB-C
    # J1 est a son emplacement d'origine, grand axe horizontal ; la grappe d'alimentation est
    # a l'est, les poussoirs BOOT / RESET au sud. Rangee basse (A) : D-, CC1 et VBUS sortent
    # par le sud et filent vers l'est dans la bande de 3 mm entre le connecteur et les
    # poussoirs. Rangee haute (B) : VBUS, CC2, D+ et D- sortent par le nord, entre les deux
    # pattes hautes, et contournent le connecteur par l'est ; VBUS, CC2 et D- rejoignent
    # ensuite la grappe par un pont F.Cu, D+ arrive directement sur la protection (U2).
    DP, DN = C + 'USB_DP', C + 'USB_DN'
    CC1, CC2, CC1S, CC2S = C + 'CC1', C + 'CC2', C + 'CC1_SENSE', C + 'CC2_SENSE'
    YDN, YCC1, YV = JY + 3.3, JY + 4.0, JY + 5.022      # couloirs sud : D-, CC1, VBUS
    yn = J1Y - 3.478                                    # couloir nord de VBUS (le plus proche du connecteur)
    xe = J1X + 5.0                                      # descente de VBUS a l'est du connecteur
    # VBUS : liaisons entre rangees
    T(VBUS, 'B.Cu', 0.3, [P('J1', 'B9'), P('J1', 'A4')])
    T(VBUS, 'B.Cu', 0.3, [P('J1', 'B4'), P('J1', 'A9')])
    # VBUS, paire ouest : sortie sud, couloir large jusqu'au fusible et a la diode de protection
    ax, ay = P('J1', 'A4')
    fx, fy = P('F1', '1')
    T(VBUS, 'B.Cu', 0.3, [(ax, ay), (ax, YV)])
    T(VBUS, 'B.Cu', 1.4, [(ax, YV), (fx, YV)])
    T(VBUS, 'B.Cu', 1.0, [(fx, YV), (fx, fy), P('D201', '1')])
    # VBUS, paire est : sortie nord, tour de la patte nord-est, puis pont F.Cu (deux vias a
    # chaque bout) par-dessus les couloirs D- et CC1, jusque dans le couloir VBUS
    bx, by = P('J1', 'B4')
    T(VBUS, 'B.Cu', 0.3, [(bx, by), (bx, yn + 0.5), (bx + 0.5, yn)])
    T(VBUS, 'B.Cu', 0.5, [(bx + 0.5, yn), (xe - 0.5, yn), (xe, yn + 0.5), (xe, J1Y - 1.678)])
    for y in (J1Y - 2.578, J1Y - 1.678, YV - 0.35, YV + 0.35):
        V(VBUS, xe, y)
    T(VBUS, 'F.Cu', 0.8, [(xe, J1Y - 2.578), (xe, YV + 0.35)])
    # D+ : liaison en diagonale entre les deux rangees, sortie nord, arrivee directe sur U2
    T(DP, 'B.Cu', 0.15, [P('J1', 'B6'), J(0.3, -0.5), J(-0.3, 0.5), P('J1', 'A6')])
    bx, by = P('J1', 'B6')
    u3 = P('U2', '3')
    T(DP, 'B.Cu', S, [(bx, by), (bx, yn - 0.6), (bx + 0.5, yn - 1.1), (u3[0] - 4.212, yn - 1.1), (u3[0], yn + 3.112), u3])
    T(DP, 'B.Cu', S, [P('U2', '3'), P('U2', '4'), U(8.6, 0.25), U(11.0, 2.65)])
    # D- : rangee basse -> couloir sud -> U2 ; rangee haute -> sortie nord (couloir exterieur),
    # via, pont F.Cu par-dessus D+, CC2 et le couloir VBUS, via sur le couloir sud
    ax, ay = P('J1', 'A7')
    u1 = P('U2', '1')
    T(DN, 'B.Cu', S, [(ax, ay), (ax, YDN - 0.778), (ax + 0.778, YDN), (u1[0], YDN), u1])
    T(DN, 'B.Cu', S, [P('U2', '1'), P('U2', '6'), U(9.934, 2.15), U(10.834, 3.05)])
    bx, by = P('J1', 'B7')
    vn, vc = (J1X + 6.9, yn - 2.15), (J1X + 7.5, YDN)
    T(DN, 'B.Cu', S, [(bx, by), (bx, yn - 1.05), (bx + 0.5, yn - 1.55), (vn[0] - 1.0, yn - 1.55), (vn[0] - 0.4, vn[1]), vn])
    V(DN, *vn)
    V(DN, *vc)
    T(DN, 'F.Cu', S, [vn, (vn[0], YDN - 0.6), vc])
    # CC2 : sortie nord, via a l'est du connecteur, pont F.Cu vers ses resistances
    bx, by = P('J1', 'B5')
    v_cc2 = U(-1.0, -1.3)
    T(CC2, 'B.Cu', S, [(bx, by), (bx, yn - 0.15), (bx + 0.5, yn - 0.65), (v_cc2[0] - 1.9, yn - 0.65), (v_cc2[0], yn + 1.25), v_cc2])
    V(CC2, *v_cc2)
    T(CC2, 'F.Cu', S, [v_cc2, U(10.4, -1.3), U(10.4, 4.0)])
    V(CC2, *U(10.4, 4.0))
    T(CC2, 'B.Cu', S, [U(10.4, 4.0), P('R4', '1')])
    T(CC2, 'B.Cu', S, [U(10.95, 4.0), U(10.95, 5.1), P('R2', '1')])
    T(CC2S, 'B.Cu', S, [P('R4', '2'), P('C202', '1'), U(14.3, 4.0), U(14.55, 3.75)])
    # CC1 : sortie sud, couloir direct jusqu'a ses resistances
    ax, ay = P('J1', 'A5')
    T(CC1, 'B.Cu', S, [(ax, ay), (ax, YCC1 - 0.778), (ax + 0.778, YCC1), P('R1', '1')])
    T(CC1, 'B.Cu', S, [U(5.5, 4.0), U(5.5, 5.1), P('R3', '1')])
    T(CC1S, 'B.Cu', S, [P('R3', '2'), P('C201', '1'), U(9.4, 5.1), U(10.2, 5.9), U(14.6, 5.9), U(16.25, 4.25)])
    # U2 : broche 5 -> +5V par pont F.Cu
    T(P5, 'B.Cu', 0.25, [P('U2', '5'), U(7.75, 1.2)])
    V(P5, *U(7.75, 1.2))
    T(P5, 'F.Cu', 0.25, [U(7.75, 1.2), U(7.75, 7.15), U(6.4, 8.5)])
    V(P5, *U(6.4, 8.5))
    # +5V : barre, bras vers U3, VBIAS par pont
    T(P5, 'B.Cu', 1.0, [P('F1', '2'), U(15.8, 8.5)])
    T(P5, 'B.Cu', 0.8, [U(15.8, 8.5), U(15.8, 15.5), U(13.4, 15.5)])
    T(P5, 'B.Cu', 0.5, [U(13.4, 15.5), U(13.4, 14.53)])
    T(P5, 'B.Cu', S, [P('U3', '4'), U(11.2, 14.53)])
    V(P5, *U(11.2, 14.53))
    T(P5, 'F.Cu', 0.25, [U(11.2, 14.53), U(11.2, 8.3)])
    V(P5, *U(11.2, 8.3))
    # commande du rail LED : fait le tour des condensateurs ; son cote sud passe sur F.Cu
    # pour que la masse de U3 et de ses condensateurs rejoigne le plan par une ouverture large
    LPE = C + 'LED_PWR_EN'
    T(LPE, 'B.Cu', S, [P('U3', '3'), U(12.65, 15.4), U(9.9, 15.4), U(9.9, 11.9)])
    bridge(LPE, [U(9.9, 11.9), U(3.4, 11.9)], S)
    T(LPE, 'B.Cu', S, [U(3.4, 11.9), U(3.4, 6.4), U(15.55, 6.4), U(17.2, 4.75)])
    T(C + 'LED_CT', 'B.Cu', S, [P('U3', '6'), P('C208', '1')])
    # sortie VDD de U3 : ilot + vias vers le plan F.Cu
    b.zone(VDD, 'B.Cu', [U(13.0, 12.95), U(13.8, 12.95), U(13.8, 12.25), U(14.9, 12.25), U(14.9, 9.25), U(13.1, 9.25), U(13.1, 12.25), U(13.0, 12.25)],
           prio=2, conn=ZC_FULL, clr=0.2, minw=0.2, name='VDD_sortie_U3')
    for dx in (13.5, 14.4):
        for dy in (9.7, 10.6, 11.5):
            V(VDD, *U(dx, dy))
    # condensateurs de reserve
    for ref, sx in (('C209', -1), ('C210', 1)):
        px, py = P(ref, '1')
        T(VDD, 'B.Cu', 0.8, [(px, py), (px + sx * 1.3, py)])
        V(VDD, px + sx * 1.3, py - 0.5)
        V(VDD, px + sx * 1.3, py + 0.5)
        T(VDD, 'B.Cu', 0.6, [(px + sx * 1.3, py - 0.5), (px + sx * 1.3, py + 0.5)])
    # masses du connecteur : de chaque cote, patte haute - broche GND haute - broche GND basse -
    # patte basse sont chainees par une piste. Le cote ouest donne sur le plan ; le cote est est
    # dans une poche fermee par D+ au nord et D- au sud, reliee au plan par deux ponts : l'un
    # sous la protection U2 (qui y prend aussi sa masse), l'autre vers le sud, par-dessus les
    # couloirs D-, CC1 et VBUS
    for sx in (-1, 1):
        gx = P('J1', 'A1' if sx < 0 else 'A12')[0]
        T(VSS, 'B.Cu', 0.25, [(gx, J1Y - 1.9), (gx, J1Y + 1.9)])
    bridge(VSS, [(U(5.1, 0)[0], P('U2', '2')[1]), U(5.1, -0.628)])
    bridge(VSS, [U(-0.7, 1.522), U(-0.7, 6.822)])
    # les deux pattes est n'ont qu'un rayon de frein thermique (VBUS les longe) : une courte piste
    # vers le cuivre de la poche double la liaison
    for dy in (-2.15, 2.15):
        T(VSS, 'B.Cu', 0.3, [J(2.4, dy), J(4.1, dy)])
    # masses des resistances CC (enfermees entre les pistes du faisceau) : pont vers le plan
    T(VSS, 'B.Cu', 0.25, [P('R1', '2'), P('C201', '2'), U(9.6, 3.072)])
    bridge(VSS, [U(9.6, 3.072), U(9.6, -0.178)])
    T(VSS, 'B.Cu', 0.25, [P('R2', '2'), P('C202', '2'), U(14.6, 4.872)])
    bridge(VSS, [U(14.6, 4.872), U(16.9, 2.572), U(16.9, 1.822)])

    # ============================================= faisceau USB -> ESP32
    VBS = C + 'VBUS_SENSE'
    y0 = JY
    lanes = [  # (net, largeur, y du couloir horizontal, c de la diagonale y = x + c)
        (DP, S, y0 + 2.65), (DN, S, y0 + 3.05), (CC2S, S, y0 + 3.75),
        (CC1S, S, y0 + 4.25), (LPE, S, y0 + 4.75), (P5, 0.5, y0 + 5.5),
    ]
    c5 = round((JY + 5.5) - (JX + 20.598), 4)
    cs = {}
    prev_y, prev_c = None, None
    for net, w, y in reversed(lanes):
        c = c5 if prev_c is None else prev_c - (prev_y - y) * math.sqrt(2)
        cs[net] = (w, y, c)
        prev_y, prev_c = y, c
    starts = {DP: U(11.0, 2.65), DN: U(10.834, 3.05), CC2S: U(14.55, 3.75), CC1S: U(16.25, 4.25), LPE: U(17.2, 4.75)}
    ends = {DP: 276.35, DN: 275.5, CC2S: 266.0, CC1S: 265.5, LPE: 265.0, P5: 243.6}
    lane_end = {}
    for net, (w, y, c) in cs.items():
        xt = y - c                      # debut de la diagonale
        xd = ends[net]                  # abscisse de la descente verticale
        pts = [(xt, y), (xd, xd + c)]
        if net in starts:
            pts.insert(0, starts[net])
        else:
            pts = [U(15.8, 8.5), U(18.8, 5.5)] + pts
        lane_end[net] = pts[-1]
        T(net, 'B.Cu', w, pts)
    # arrivees sur le module
    T(DP, 'B.Cu', S, [lane_end[DP], P('U1', '24')])
    T(DN, 'B.Cu', S, [lane_end[DN], P('U1', '23')])
    T(CC2S, 'B.Cu', S, [lane_end[CC2S], E(266.0, 339.5), E(266.6, 340.1), P('U1', '14')])
    T(CC1S, 'B.Cu', S, [lane_end[CC1S], E(265.5, 340.35), E(266.1, 340.95), P('U1', '13')])
    T(LPE, 'B.Cu', S, [lane_end[LPE], E(265.0, 340.9), E(265.9, 341.8), P('U1', '12')])
    # +5V -> regulateur
    T(P5, 'B.Cu', 0.5, [lane_end[P5], (243.6, 340.95), P('U4', '1')])
    T(P5, 'B.Cu', 0.3, [(243.6, 339.05), P('U4', '3')])
    T(P5, 'B.Cu', 0.3, [(243.6, 337.3), P('R5', '1')])
    T(P5, 'B.Cu', 0.3, [(243.6, 340.0), P('C215', '1')])
    # mesure +5V
    T(VBS, 'B.Cu', S, [P('R5', '2'), P('R6', '1')])
    T(VBS, 'B.Cu', S, [(245.5, 337.3), P('C206', '1')])
    py = P('U1', '11')[1]
    T(VBS, 'B.Cu', S, [(245.5, 337.3), (245.5, 338.0), (250.5, 338.0), (250.5 + (py - 338.0), py), P('U1', '11')])

    # ============================================================== 3V3
    # Sortie du regulateur (U4.5 / C216), puis tout de suite un via : le 3V3 circule sur F.Cu,
    # au nord de la rangee 9, pour ne pas enfermer la masse du regulateur derriere une piste.
    #  - bus F.Cu (y = YB) : tirages des boutons, point de test, couloir vers la RTC et le capteur ;
    #  - broche 3 du module : la rangee 9 se franchit sur B.Cu (x = 241.9), puis un pont F.Cu
    #    passe sous le bus des boutons.
    YB = 336.2
    XE = 280.17                          # via du couloir 3V3, entre les sorties SDA et SCL du module
    va, vb = (248.69, 340.95), (241.9, 342.3)
    T(V3, 'B.Cu', 0.4, [P('U4', '5'), P('C216', '1')])
    V(V3, *va)
    V(V3, *vb)
    T(V3, 'F.Cu', 0.4, [va, (247.34, 342.3), vb])
    T(V3, 'F.Cu', 0.3, [vb, (241.9, YB)])
    T(V3, 'F.Cu', 0.3, [(P('R22', '1')[0], YB), (XE, YB)])
    T(V3, 'B.Cu', 0.4, [vb, (241.9, 344.98)])
    V(V3, 241.9, 344.98)
    T(V3, 'B.Cu', 0.3, [(241.9, 344.98), P('R19', '1')])
    T(V3, 'F.Cu', 0.4, [(241.9, 344.98), (241.9, 348.6)])
    V(V3, 241.9, 348.6)
    yr = E(0, 350.3)[1]
    T(V3, 'B.Cu', 0.4, [(241.9, 348.6), (243.0, 349.7), (244.2, 349.7), (244.2 + (yr - 349.7), yr), (262.3, yr), E(263.15, 349.45), P('U1', '3')])
    T(V3, 'B.Cu', 0.3, [P('R13', '1'), (259.0, yr)])
    V(V3, 238.2, YB)
    T(V3, 'B.Cu', 0.3, [(238.2, YB), (238.2, 339.0), P('TP1', '1')])
    V(V3, XE, YB)
    for ref in ('R20', 'R21', 'R22'):
        px, py = P(ref, '1')
        V(V3, px, YB)
        T(V3, 'B.Cu', 0.3, [(px, YB), (px, py)])
    # boutons
    BTN = {'SW1': C + 'BTN_BRIGHT', 'SW2': C + 'BTN_MIN1', 'SW3': C + 'BTN_MIN5', 'SW4': C + 'BTN_HOUR'}
    lane_y = {'SW1': 346.2, 'SW2': 346.7, 'SW3': 347.1, 'SW4': 347.5}
    pin = {'SW1': '10', 'SW2': '9', 'SW3': '8', 'SW4': '6'}
    # les couloirs arrivent plus haut que leurs broches : ils descendent en diagonales paralleles
    # (0.42 mm d'axe en axe), avant que la mesure du +5V ne les rejoigne par le nord
    fan_x = {'SW1': 251.0, 'SW2': 250.9, 'SW3': 250.7, 'SW4': 250.5, 'LED': 250.3}
    for sw, ref_r, ref_c, x in (('SW2', 'R20', 'C225', 215.0), ('SW3', 'R21', 'C226', 195.0), ('SW4', 'R22', 'C227', 175.0)):
        net, ly = BTN[sw], lane_y[sw]
        px, py = P('U1', pin[sw])
        T(net, 'B.Cu', S, [P(sw, '1'), (x - 1.5, 343.3), (x - 2.5, 344.3), (x - 2.5, ly - 0.6), (x - 1.9, ly), (fan_x[sw], ly), (fan_x[sw] + (py - ly), py), (px, py)])
        T(net, 'B.Cu', S, [P(ref_r, '2'), P(sw, '1')])
        T(net, 'B.Cu', S, [P(ref_c, '1'), (x - 1.5, P(ref_c, '1')[1])])
    px, py = P('U1', '10')
    T(BTN['SW1'], 'B.Cu', S, [P('SW1', '1'), (236.5, 345.9), (236.8, 346.2), (fan_x['SW1'], 346.2), (fan_x['SW1'] + (py - 346.2), py), (px, py)])
    # donnees LED : bas de la matrice puis bord gauche
    LD = C + 'LED_DATA_3V3'
    px, py = P('U1', '5')
    T(LD, 'B.Cu', S, [(px, py), (fan_x['LED'] + (py - 347.9), py), (fan_x['LED'], 347.9), (169.5, 347.9), (160.4, 357.0), (58.0, 357.0), (52.2, 351.2), (52.2, 68.5), P('U5', '2')])
    T(LD, 'B.Cu', S, [(52.2, 70.9), P('R8', '1')])

    # ================================================== BOOT / RESET (EN)
    # Les deux poussoirs sont sous le port USB. Leurs lignes partent du module, passent sur
    # F.Cu au sud de la derniere rangee, font le tour par la gauche et reviennent par
    # l'entre-rangees 7-8 : c'est le seul chemin F.Cu (F.Cu ne traverse pas une rangee, et cet
    # entre-rangees est ouvert a gauche), et il n'entaille pas le plan de masse. Environ 450 mm
    # chacune, sans consequence pour deux entrees statiques tirees au 3V3 par 10 k au pied du
    # module (EN y a en plus son condensateur de 1 uF).
    BOOT, EN = C + 'ESP_BOOT', C + 'ESP_EN'
    YBO, YEN = 351.9, 352.6              # couloirs F.Cu du bas (BOOT au nord)
    XBO, XEN = 50.0, 49.3                # couloirs F.Cu de gauche (BOOT a l'est)
    YBO2, YEN2 = 273.1, 272.4            # couloirs F.Cu de l'entre-rangees 7-8 (BOOT au sud)
    px, py = P('U1', '4')
    vb0, vb1 = (253.0, py), (195.2, YBO2)
    T(BOOT, 'B.Cu', S, [(px, py), vb0])                  # passe par R13 (tirage) et TP6
    V(BOOT, *vb0)
    T(BOOT, 'F.Cu', S, [vb0, (vb0[0] - abs(YBO - py), YBO), (XBO + 0.9, YBO), (XBO, YBO - 0.9), (XBO, YBO2 + 0.9), (XBO + 0.9, YBO2), vb1])
    V(BOOT, *vb1)
    sx, sy = P('SW6', '1')
    T(BOOT, 'B.Cu', S, [vb1, (vb1[0] + (sy - YBO2), sy), (sx, sy), P('SW6', '1', 1)])     # les deux pastilles de signal
    px, py = P('U1', '45')
    ve0, ve1 = E(262.4, 351.2), (196.2, YEN2)
    T(EN, 'B.Cu', S, [(px, py), (284.2, py)])
    V(EN, 284.2, py)
    T(EN, 'F.Cu', S, [(284.2, py), (262.4, py), ve0])       # sous le module
    V(EN, *ve0)
    T(EN, 'B.Cu', S, [ve0, P('C220', '1')])              # passe par TP5 et R12 (tirage)
    T(EN, 'F.Cu', S, [ve0, (252.0, ve0[1]), (252.0 - abs(YEN - ve0[1]), YEN), (XEN + 0.9, YEN), (XEN, YEN - 0.9), (XEN, YEN2 + 0.9), (XEN + 0.9, YEN2), ve1])
    V(EN, *ve1)
    sx, sy = P('SW5', '1')
    # sous SW6, entre ses deux rangees de pastilles
    T(EN, 'B.Cu', S, [ve1, (ve1[0] + (SWY - YEN2), SWY), (sx - (sy - SWY - 0.775), SWY), (sx, sy - 0.775), (sx, sy), P('SW5', '1', 1)])
    # cote est du module
    T(C + 'STATUS_LED', 'B.Cu', S, [P('U1', '34'), P('R14', '1')])
    T(C + 'LED_A', 'B.Cu', S, [P('R14', '2'), P('D202', '2')])
    LR3, LR = C + 'LED_RETURN_3V3', '/LED_RETURN'
    T(LR3, 'B.Cu', S, [P('U1', '36'), P('R10', '2')])
    T(C + 'ESP_TX', 'B.Cu', S, [P('U1', '39'), E(285.5, 346.05)])
    T(C + 'ESP_RX', 'B.Cu', S, [P('U1', '40'), E(288.4, 346.9)])

    # ============================================ angles de la matrice
    D99, D100, D11, D12 = 'Net-(D99-DOUT)', 'Net-(D100-DIN)', 'Net-(D11-DOUT)', 'Net-(D12-DIN)'
    T(D99, 'B.Cu', S, [(351.5, 312.0), P('R24', '2')])
    T(D100, 'B.Cu', S, [P('R24', '1'), (351.5, 342.3), (352.2, 343.0), (353.0, 343.0)])
    T(D11, 'B.Cu', S, [(348.5, 60.6), (349.71, 60.6), (351.6, 58.71)])
    T(D12, 'B.Cu', S, [P('R23', '2'), (351.6, 55.4)])
    # condensateurs de reserve sur les vias VDD d'angle du v1
    T(VDD, 'B.Cu', 0.6, [(355.8, 54.958), P('C212', '1')])
    T(VDD, 'B.Cu', 0.6, [(352.122, 352.883), P('C214', '1')])
    T(VDD, 'B.Cu', 0.6, [(57.3, 52.542), (57.642, 52.2), P('C213', '1')])
    T(VDD, 'B.Cu', 0.6, [(55.031, 350.208), P('C211', '1')])
    # haut-gauche : tampon 5 V et resistance serie
    LDIN = '/LED_DIN'
    T(LDIN, 'B.Cu', S, [P('U5', '4'), P('R9', '1')])
    T('Net-(D1-DIN)', 'B.Cu', S, [P('R9', '2'), (59.21, 66.51), (58.3, 65.6)])
    T(VDD, 'B.Cu', 0.3, [P('U5', '5'), (57.6, 69.45), (57.75, 69.6), P('C217', '1'), (58.22, 70.75)])
    V(VDD, 58.22, 70.75)

    # ================================================ LED des minutes
    # Quatre LED aux angles de la carte, a la suite de la matrice : D110 -> bas-gauche ->
    # haut-gauche -> haut-droite -> bas-droite -> retour de chaine vers le module. Tout est sur
    # F.Cu, dans la couronne exterieure, a 2.3 mm au-dela des trous de vis ; chaque LED reprend
    # le motif de la matrice (condensateur, via de masse sous le boitier).
    corners = minute_leds()

    def L(led, pad):
        _, x, y, r = corners[led]
        dx, dy = rot(LED_ANCHOR[pad], r)
        return (round(x + dx, 4), round(y + dy, 4))

    for led, (cap, x, y, r) in corners.items():
        vx, vy = rot((-0.48, -1.28), r)
        via = (round(x + vx, 4), round(y + vy, 4))
        V(VSS, *via)
        T(VSS, 'F.Cu', S, [P(cap, '2'), via, L(led, '1')])
    # sortie de la matrice : le via v1 de D110 est enferme par la piste des donnees (B.Cu) et par
    # BOOT / RESET (F.Cu) ; il passe sous ces deux dernieres sur B.Cu, puis repart sur F.Cu
    D110 = 'Net-(D110-DOUT)'
    v110, yh = (57.0349, 350.036), 354.2
    T(D110, 'B.Cu', S, [v110, (v110[0], yh)])
    V(D110, v110[0], yh)
    dx, dy = L('D111', '2')
    T(D110, 'F.Cu', S, [(v110[0], yh), (dx + 3.55, yh + (v110[0] - dx - 3.55)), (dx + 3.55, dy - 0.85), (dx + 2.7, dy), (dx, dy)])
    MTL, MTR, MBR = '/MIN_TL_IN', '/MIN_TR_IN', '/MIN_BR_IN'
    (ax, ay), (bx, by) = L('D111', '4'), L('D112', '2')
    T(MTL, 'F.Cu', S, [(ax, ay), (ax, by + 3.55 + (ax - bx)), (bx, by + 3.55), (bx, by)])
    (ax, ay), (bx, by) = L('D112', '4'), L('D113', '2')
    T(MTR, 'F.Cu', S, [(ax, ay), (bx - 3.55 - (ay - by), ay), (bx - 3.55, by), (bx, by)])
    (ax, ay), (bx, by) = L('D113', '4'), L('D114', '2')
    T(MBR, 'F.Cu', S, [(ax, ay), (ax, by - 3.55 - (bx - ax)), (bx, by - 3.55), (bx, by)])
    # retour de fin de chaine : en diagonale dans l'angle bas-droit, puis via au pied de R10
    ax, ay = L('D114', '4')
    vr = (296.0, 347.5)
    py = P('R10', '1')[1]
    T(LR, 'B.Cu', S, [P('R10', '1'), (vr[0] - abs(vr[1] - py), py), vr])
    V(LR, *vr)
    T(LR, 'F.Cu', S, [vr, (ax - 0.4 - (ay - vr[1]), vr[1]), (ax - 0.4, ay), (ax, ay)])

    # =============================================== I2C / RTC / capteur
    # Cinq couloirs montent du module le long de x = 279..281, a l'est des deux trous de vis
    # (x = 275.5) : INT et SDA sont serres contre le 3V3 pour laisser de la place autour des trous.
    # Puis ils partent vers l'ouest : INT, SDA, 3V3, SCL (le 3V3 entre SDA et SCL, comme sur les
    # pastilles du capteur) et, a l'exterieur, le + de la pile.
    SCL, SDA, INT = C + 'I2C_SCL', C + 'I2C_SDA', C + 'RTC_INT'
    VB, BAT = C + 'RTC_VBACKUP', C + 'BAT_P'
    YBA, YS, Y3, YD, YI = 98.7, 99.4, 100.1, 100.8, 101.5      # couloirs pile / SCL / 3V3 / SDA / INT
    XI, XD, X3, XS, XBA = 278.9, 279.35, 279.8, 280.5, 281.2
    px, py = P('U1', '25')
    T(INT, 'B.Cu', S, [(px, py), (px, 337.2), (XI, 337.2 - (XI - px)), (XI, YI + 0.5), (XI - 0.5, YI), (246.45, YI), P('U6', '3')])
    px, py = P('U1', '27')
    T(SDA, 'B.Cu', S, [(px, py), (px, 336.9), (XD, 336.9 - (XD - px)), (XD, YD + 0.5), (XD - 0.5, YD), (203.6, YD), (203.1, YD - 0.5), P('U7', '4')])
    T(SDA, 'B.Cu', S, [(245.55, YD), P('U6', '2')])
    px, py = P('U1', '30')
    T(SCL, 'B.Cu', S, [(px, py), (px, 335.9), (XS, 335.9 - (px - XS)), (XS, YS + 0.5), (XS - 0.5, YS), (207.4, YS), (206.9, YS - 0.5), P('U7', '1')])
    V(SCL, 243.2, YS)
    T(SCL, 'F.Cu', S, [(243.2, YS), (243.2, 103.6)])
    V(SCL, 243.2, 103.6)
    T(SCL, 'B.Cu', S, [(243.2, 103.6), P('U6', '8')])
    T(V3, 'B.Cu', S, [(XE, YB), (X3, YB - (XE - X3)), (X3, Y3 + 0.5), (X3 - 0.5, Y3), (206.13, Y3), (205.63, Y3 - 0.5), P('U7', '2'), P('C223', '1')])
    T(V3, 'B.Cu', S, [P('R17', '1'), (205.63, 84.0)])
    T(SDA, 'B.Cu', S, [P('R17', '2'), (203.1, 84.0)])
    # alimentation de la RTC : pont F.Cu sous SDA / INT depuis le couloir 3V3
    V(V3, 240.6, Y3)
    T(V3, 'F.Cu', 0.25, [(240.6, Y3), (240.6, 105.0)])
    V(V3, 240.6, 105.0)
    T(V3, 'B.Cu', 0.3, [(240.6, 105.0), (246.45, 105.0), P('U6', '6')])
    # sauvegarde RTC : la pile est a cote de l'ESP32 ; son + monte par le couloir exterieur et
    # rejoint la resistance serie de la RTC par un pont F.Cu sous SCL / 3V3 / SDA
    T(VB, 'B.Cu', S, [P('R15', '2'), P('U6', '1')])
    T(VB, 'B.Cu', S, [(P('C221', '1')[0], 102.4), P('C221', '1')])
    (bx, by), (cx, cy) = P('BT1', '1'), P('BT1', '2')
    T(BAT, 'B.Cu', S, [(bx, by), (XBA + 1.0, by), (XBA, by - 1.0), (XBA, YBA + 0.5), (XBA - 0.5, YBA), (239.6, YBA)])
    bridge(BAT, [(239.6, YBA), (239.6, 102.4)], S)
    T(BAT, 'B.Cu', S, [(239.6, 102.4), P('R15', '1')])
    T(BAT, 'B.Cu', S, [(cx, cy), (cx, cy - 3.9), (bx, by - 3.9), (bx, by)])      # les deux lames du support

    # ======================================== continuite du plan de masse
    # Les pistes B.Cu decoupent le plan VSS ; chaque pont ci-dessous (via - F.Cu - via)
    # relie deux morceaux que le cuivre B.Cu seul laisserait separes ou mal relies (controle :
    # commande `check`, qui simule le remplissage et exige un plan d'un seul tenant).
    # couloirs I2C / 3V3 / pile (5 pistes sur toute la hauteur) : est <-> centre de la carte,
    # un pont par entre-rangees sur deux, a l'ecart des deux trous de vis
    for y in (149.0, 203.0, 257.0, 295.7):
        bridge(VSS, [(277.5, y), (282.1, y)])
    # descente +5V vers le regulateur : coin entre le faisceau USB et le regulateur
    for y in (295.7, 326.6):
        bridge(VSS, [(242.55, y), (244.65, y)])
    # piste de mesure du +5V : poche du regulateur (C216, U4) <-> coin ci-dessus
    bridge(VSS, [(249.3, 337.0), (249.3, 339.1)])
    # condensateur de sauvegarde de la RTC, enferme entre les couloirs
    T(VSS, 'B.Cu', 0.25, [P('C221', '2'), (242.0, 101.5)])
    bridge(VSS, [(242.0, 101.5), (242.0, 103.75)])
    # bande entre SDA et 3V3 sous le capteur de lumiere (contient le via de masse d'une LED)
    bridge(VSS, [(204.3, 88.0), (202.0, 88.0)])
    # bande au sud du bus des boutons <-> poches des boutons, sous le bus
    for x in (200.0, 225.0):
        bridge(VSS, [(x, 345.3), (x, 348.6)])
    # module ESP32 : la pastille d'angle isolee par le faisceau est reliee sous le module ; les
    # broches GND des cotes traversent leur frein thermique (masse continue sous le module),
    # en passant par les condensateurs de decouplage de la broche 3
    T(VSS, 'B.Cu', S, [P('U1', '63'), E(270.3, 340.0)])
    T(VSS, 'B.Cu', 0.3, [P('C219', '2'), P('U1', '2'), (270.0, P('U1', '2')[1])])
    T(VSS, 'B.Cu', 0.4, [P('C218', '2'), (266.0, P('U1', '1')[1]), P('U1', '1'), (270.0, P('U1', '1')[1])])
    for n in ('42', '43'):
        px, py = P('U1', n)
        T(VSS, 'B.Cu', 0.3, [(280.9, py), (px, py), (284.2, py)])
    # broches de masse coincees entre leurs voisines (un seul rayon de frein thermique possible) :
    # une courte piste vers le plan double la liaison
    T(VSS, 'B.Cu', 0.3, [P('U4', '2'), (247.6, 340.0)])
    T(VSS, 'B.Cu', S, [P('U2', '2'), (U(5.2, 0)[0], P('U2', '2')[1])])
    T(VSS, 'B.Cu', 0.25, [P('U3', '5'), (U(11.0, 0)[0], P('U3', '5')[1])])
    T(VSS, 'B.Cu', 0.25, [P('U3', '5'), (P('U3', '5')[0], P('U3', '9')[1])])     # broche GND -> plage centrale
    return b


VIEWS = {
    'usb': (193, 255, 237, 284, 60),
    'esp': (236, 330, 312, 376, 40),
    'boutons': (168, 332, 242, 359, 40),
    'haut_gauche': (-6, -8, 76, 76, 20),
    'haut_droite': (334, -8, 416, 74, 20),
    'bas_droite': (334, 332, 416, 414, 20),
    'bas_gauche': (-6, 332, 76, 414, 20),
    'minute_bg': (-5, 393, 15, 413, 80),
    'minute_hg': (-5, -7, 15, 13, 80),
    'minute_hd': (395, -7, 415, 13, 80),
    'minute_bd': (395, 393, 415, 413, 80),
    'rtc': (232, 94, 286, 110, 60),
    'capteur': (196, 72, 214, 104, 60),
    'carte': (-6, -8, 416, 414, 5),
}


def check_design(b):
    """Les positions et le contour imposes par la mecanique correspondent-ils a design.toml ?

    Verifie aussi que chaque composant du dos tombe dans un evidement de la plaque L4 du corps."""
    i, pm = DESIGN['interfaces'], DESIGN['pcb']['main']
    want = {'J1': K(i['usb']['x'], i['usb']['y']),
            'BT1': K(i['battery']['x'], i['battery']['y']),
            'SW6': K(*i['service']['boot']), 'SW5': K(*i['service']['reset'])}
    for n, x in enumerate(i['buttons']['x'], 1):
        want['SW%d' % n] = K(x, i['buttons']['y'])
    for n, (x, y) in enumerate(DESIGN['block']['screws'], 1):
        want['H%d' % n] = K(x, y)
    for led, (cap, x, y, r) in minute_leds().items():
        want[led] = (x, y)
    want['U1'] = (round(i['esp']['x'] + OFF[0], 3), U1Y)
    bad = 0
    for ref, (wx, wy) in want.items():
        x, y, _ = b.pos(ref)
        if abs(x - wx) > 0.01 or (wy is not None and abs(y - wy) > 0.01):
            bad += 1
            print('  ECART design.toml', ref, (x, y), 'attendu', (wx, wy))
    cy = b.courtyard('U7').centroid          # fenetre du capteur = centre du boitier
    ax, ay = K(i['als']['x'], i['als']['y'])
    if abs(cy.x - ax) > 0.05 or abs(cy.y - ay) > 0.05:
        bad += 1
        print('  ECART design.toml U7', (round(cy.x, 3), round(cy.y, 3)), 'attendu', (ax, ay))
    # contour de la carte et decoupe d'antenne
    outer, cuts = b.board_area()
    x0, y0 = K(pm['x'], pm['y'])
    for name, got, exp in (('contour', outer.bounds, (x0, y0, x0 + pm['w'], y0 + pm['h'])),
                           ('decoupe d\'antenne', cuts[0].bounds if len(cuts) == 1 else None,
                            K(*pm['antenna_cutout'][:2]) + K(*pm['antenna_cutout'][2:]))):
        if got is None or max(abs(g - e) for g, e in zip(got, exp)) > 0.01:
            bad += 1
            print('  ECART design.toml', name, got, 'attendu', exp)
    # aucun puits de lumiere ne doit voir une decoupe de la carte
    from shapely.geometry import Point
    g = DESIGN['grid']
    wells = [('D%d' % (r * g['cols'] + (c if r % 2 == 0 else g['cols'] - 1 - c) + 1),
              Point(*K(g['x_first'] + c * (g['x_last'] - g['x_first']) / (g['cols'] - 1),
                       g['y_first'] + r * (g['y_last'] - g['y_first']) / (g['rows'] - 1))))
             for r in range(g['rows']) for c in range(g['cols'])]
    gaps = sorted((c.distance(cut) - g['well_d'] / 2, name) for name, c in wells for cut in cuts)
    print('puits / decoupe d\'antenne : ' + ', '.join('%s a %.2f mm' % (n, d) for d, n in gaps[:2]))
    if gaps[0][0] < 1.5:
        bad += 1
        print('  DECOUPE TROP PRES D\'UN PUITS')
    # tout ce qui est soude au dos doit tomber dans un evidement de la plaque L4 (ailleurs la carte
    # porte sur du MDF)
    from shapely.geometry import box
    from shapely.ops import unary_union
    cv, bt = DESIGN['cavities'], i['buttons']
    r, h = cv['corner_r'], cv['button'] / 2
    boxes = [q['box'] for q in cv['boxes']] + [[x - h, bt['y'] - h, x + h, bt['y'] + h] for x in bt['x']]
    void = unary_union([box(*(K(*q[:2]) + K(*q[2:]))).buffer(-r).buffer(r, 16) for q in boxes])
    hang = Point(*K(i['hang']['x'], i['hang']['y']))                   # ecrou M5 de l'accroche murale
    hang_r = i['hang']['nut_af'] / 2 / math.cos(math.pi / 6)
    n_back = 0
    for ref, f in b.fps.items():
        if f['layer'] != 'B.Cu':
            continue
        n_back += 1
        cy = b.courtyard(ref)
        body = unary_union(([cy] if cy is not None else []) + [q.geom for q in b.pads(ref) if 'B.Cu' in q.layers])
        if not void.contains(body.buffer(cv['margin'] - 1e-6)):
            bad += 1
            print('  COMPOSANT HORS EVIDEMENT', ref, [round(v, 2) for v in body.bounds])
        if body.distance(hang) < hang_r + 0.5:
            bad += 1
            print('  COMPOSANT SOUS L\'ECROU D\'ACCROCHE', ref)
    print('plaque L4 : %d composants du dos, tous dans un evidement (jeu >= %g mm)' % (n_back, cv['margin'])
          if not bad else 'plaque L4 : voir ci-dessus')
    print('positions mecaniques (design.toml) : %d ecart(s)' % bad)
    return bad


if __name__ == '__main__':
    cli(lambda snap: route(place(load(snap))), VIEWS, sys.argv, __doc__, extra_check=check_design)
