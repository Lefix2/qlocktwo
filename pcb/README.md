# Électronique

Une carte de 418 × 418 mm, 2 couches. Devant, les 110 LED de la matrice, en serpentin depuis le haut gauche, puis les
4 LED des minutes (D111 à D114 : bas gauche, haut gauche, haut droite, bas droite). Tout le reste est au dos.
[Schéma](../docs/schema/qlocktwo_main.pdf), [brochage](../firmware/README.md).

![Dos de la carte](../docs/pcb/main_dos_controleur.png)

| Fonction | Choix |
|---|---|
| Alimentation | USB-C 5 V, TVS, fusible réarmable de 3 A ; l'ESP32 mesure les lignes CC et le 5 V |
| LED | SKC6812RGBW-NW : rouge, vert, bleu et blanc neutre dans un boîtier de 5 mm |
| Rail des LED | TPS22965 : démarrage progressif, extinction complète ; 6 × 47 µF répartis |
| Contrôleur | ESP32-S3-MINI-1-N8 ; antenne au-dessus d'une découpe de 45 × 19 mm, sans cuivre à moins de 15 mm |
| Données des LED | 74AHCT1G125 (3,3 → 5 V) contre D1 ; la fin de chaîne revient à l'ESP32, pour un autotest |
| Heure | RV-3032-C7 et sa pile CR1220 |
| Lumière ambiante | VEML7700, derrière un trou du fond |
| Boutons | PTS647 de 5 mm sous les cabochons ; BOOT et RESET derrière des trous d'épingle |
| Dépannage | R23 et R24 (0 Ω) isolent les rangées 1 et 2, 9 et 10 de la matrice |

## Routage

Devant, un plan VDD ; au dos, la masse. Chaque piste du dos entaille ce plan : 15 ponts côté LED le recousent, et les
liaisons longues (3,3 V, LED des minutes, BOOT, RESET) passent côté LED. On ne croise qu'entre deux rangées : la chaîne
des LED barre chacune d'elles.

![Îlots du plan de masse, un par couleur](../docs/pcb/main_routage_dos.png)

Le routage est décrit dans `scripts/main_layout.py`, qui contrôle isolements, continuité et évidements de la cale L4,
puis il est reporté dans KiCad. `matrice_v1.json` liste le cuivre repris de la carte v1. Les fichiers KiCad se modifient
dans KiCad ou par le serveur Konnect, jamais à la main.

```
cd pcb/scripts
"C:\Program Files\KiCad\10.0\bin\python.exe" board_dump.py ../main/qlocktwo_main.kicad_pcb build/board.json --fills
uv run --no-project --with shapely --with matplotlib python main_layout.py build/board.json check     # le plan est bon
uv run --no-project --with shapely --with matplotlib python main_layout.py build/board.json verify    # KiCad le suit
```

`lib/` contient les symboles, empreintes et modèles 3D absents de KiCad : ceux de LCSC, et deux que génère
`scripts/models3d.py`.
