# QLOCKTWO DIY 45

Réplique personnelle d'une horloge à lettres QLOCKTWO Classic de 45 × 45 cm, en français : carte à ESP32-S3, corps en
MDF découpé au laser, façade gravée.

**[Présentation et vue éclatée en 3D](https://lefix2.github.io/qlocktwo/)**

![L'horloge au mur, image calculée](site/src/assets/apercu.jpg)

Révision 2.10 : mécanique et carte dessinées et contrôlées, encore jamais fabriquées. Le programme de l'ESP32 reste à
écrire.

| Où | Quoi |
|---|---|
| [`docs/montage.md`](docs/montage.md) | faire fabriquer, assembler, accrocher |
| [`docs/plans_cotes.pdf`](docs/plans_cotes.pdf) | plans cotés |
| [`common/design.toml`](common/design.toml) | toutes les cotes et leurs raisons, lues par le reste du dépôt |
| [`mech/`](mech/README.md) | modèle 3D, découpes, impression 3D |
| [`pcb/`](pcb/README.md) | projet KiCad, fichiers JLCPCB |
| [`firmware/`](firmware/README.md) | brochage et table des LED |
| [`site/`](site/src) | page de présentation : texte et scène dans `src/`, images calculées par `outils/` |
| [`docs/renders/`](docs/renders), [`docs/pcb/`](docs/pcb), [`docs/schema/`](docs/schema) | images et schéma générés |

## Modifier le projet

1. Changer une cote dans `common/design.toml`, la carte dans KiCad ou un texte.
2. Lancer `python tools/maj.py`. Il refait ce qui n'est plus à jour (découpes, plans, rendus, fichiers JLCPCB, images
   du site), après avoir contrôlé la mécanique et la carte, puis signale les liens morts et les valeurs périmées de la
   documentation. `--verifier` contrôle sans rien refaire.
3. Envoyer sur `main` : GitHub refait les contrôles et publie le site.

`python tools/export_production.py` rassemble dans `Downloads` le dossier à envoyer aux fabricants. Pour voir le site
avant de l'envoyer : `uv run --directory mech python -m qlockmech site`, puis `python -m http.server -d site/dist`.

Il faut [uv](https://docs.astral.sh/uv/) et KiCad 10, plus Chrome et Blender 4 pour les images du site.
