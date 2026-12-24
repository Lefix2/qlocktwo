# QLOCKTWO DIY 45

Réplique personnelle d'une horloge à lettres QLOCKTWO Classic de 45 × 45 cm : carte à ESP32-S3, corps en MDF, façade en
PMMA ou en métal aux lettres découpées au laser, en français, en allemand ou en anglais.

**[Présentation et vue éclatée en 3D](https://lefix2.github.io/qlocktwo/)** ·
**[Application de réglage](https://lefix2.github.io/qlocktwo/app/)**

![L'horloge au mur](site/src/assets/apercu.jpg)

Révision 2.15 : conception terminée et contrôlée, programme essayé sur émulateur, premier exemplaire à fabriquer.

| Où | Quoi |
|---|---|
| [`docs/montage.md`](docs/montage.md) | faire fabriquer, programmer, assembler, accrocher |
| [`docs/utilisation.md`](docs/utilisation.md) | premier démarrage, boutons, animations météo |
| [`docs/plans_cotes.pdf`](docs/plans_cotes.pdf) | plans cotés |
| [`common/design.toml`](common/design.toml) | toutes les cotes et leurs raisons, lues par le reste du dépôt |
| [`mech/`](mech/README.md) | modèle 3D, découpes, impression 3D |
| [`pcb/`](pcb/README.md) | projet KiCad, fichiers JLCPCB |
| [`common/langues/`](common/langues) | grille et phrases de chaque langue |
| [`firmware/`](firmware/README.md) | programme de l'ESP32, brochage, protocole Bluetooth |
| [`app/`](app) | application de réglage par Bluetooth, publiée avec le site |
| [`site/`](site/src) | page de présentation : texte et scène dans `src/`, images et tables calculées par `outils/` |
| [`docs/renders/`](docs/renders), [`docs/pcb/`](docs/pcb), [`docs/schema/`](docs/schema) | images et schéma générés |

## Modifier le projet

1. Changer une cote dans `common/design.toml`, la carte dans KiCad, le programme ou un texte.
2. Lancer `python tools/maj.py`. Il refait ce qui n'est plus à jour (découpes, plans, rendus, fichiers JLCPCB, programme,
   images du site), après avoir contrôlé la mécanique et la carte et essayé le programme, puis signale les liens morts et
   les valeurs périmées de la documentation. `--verifier` contrôle sans rien refaire.
3. Envoyer sur `main` : GitHub refait les contrôles et publie le site.

`python tools/export_production.py` rassemble dans `Downloads` le dossier à envoyer aux fabricants. Pour voir le site
avant de l'envoyer : `uv run --directory mech python -m qlockmech site`, puis `python -m http.server -d site/dist`.

Il faut [uv](https://docs.astral.sh/uv/) et KiCad 10, Docker pour le programme, Chrome et Blender 4 pour les images du site.
