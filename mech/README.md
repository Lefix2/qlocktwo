# Mécanique

Modèle paramétrique en Python ([build123d](https://github.com/gumyr/build123d)). `common/design.toml` donne les cotes,
avec la raison de chacune ; `qlockmech/` en tire les pièces, les contrôles, les fichiers de découpe, les plans et le site.

![Vue éclatée](../docs/renders/05_eclate.png)

De l'avant vers l'arrière : façade et ses pastilles d'acier, film, bloc lumière (panneaux L1 et L2), carte, cadre
(couronnes L1, L2 et L3), cale L4, fond.

## Principes

- **Comme l'originale** : ouverture par l'avant, dos plein, cadre fin, bloc tenu par les 16 vis aux mêmes endroits,
  façade aimantée.
- **Deux épaisseurs de MDF**, 5 et 3 mm. Le cadre et le bloc se découpent l'un dans l'autre, dans les mêmes plaques.
- **Carte en sandwich.** La cale L4 n'est évidée qu'au droit des composants : elle porte 97 % du dos de la carte et la
  retient quand on débranche l'USB.
- **Aucun trou traversant.** Les vis passent librement dans le bloc et la carte, se prennent dans L4 et finissent dans le
  fond.
- **Avant-trou de 1 mm** dans L4, plus petit que d'habitude : seule la pointe conique de la vis y mord.
- **Film entier.** Il recouvre les vis et les 8 aimants, noyés dans le panneau L1.
- **Une façade par langue.** Les lettres de [`assets/lettres.svg`](assets/lettres.svg) y suivent la grille de
  [`common/langues`](../common/langues).

![Coupe d'une vis et d'un aimant](../docs/renders/13_coupe_vis_pourtour.png)

## Tenue calculée

| Cas | Effort | Résistance |
|---|---|---|
| poids de l'horloge sur la vis M5 | 39 N | 221 N, à la rupture du bois autour de la vis |
| horloge tirée par le bas | bras de levier de 16 | le fond se poinçonne pour 20 N tirés |
| façade sur ses aimants, par frottement | 7 N en PMMA de 3 mm, 11 N en aluminium de 2 mm | marge de 3,3 et 2,2 |
| une vis à bois dans L4 | 10 N au plus | 66 N ; 11 N avec un avant-trou de 2 mm |

Ce sont des calculs prudents, détaillés dans `qlockmech/checks.py` : rien n'a encore été essayé.

## Commandes

```
cd mech
uv run python -m qlockmech info      # empilement et niveaux
uv run python -m qlockmech check     # jeux, alignements, interférences, tenue, masse
uv run python -m qlockmech export    # DXF, STL, STEP   (--kerf 0.15 : trait du laser compensé)
uv run python -m qlockmech render    # rendus et plans   (--only 05 13 : ces vues seulement)
```

## Repère

Vu de face, origine au coin haut gauche du corps, `x` vers la droite, `y` vers le bas, en mm. La profondeur `d` vaut 0 sur
la face avant du cadre et devient négative vers le mur. KiCad = horloge + (−20, −22).
