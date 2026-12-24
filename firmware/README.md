# Programme de l'horloge

C++17 sur ESP-IDF 5.5, pour l'ESP32-S3-MINI-1-N8 de la carte. Ce que fait l'horloge est décrit dans
[Utiliser l'horloge](../docs/utilisation.md), l'écriture dans la carte dans
[Fabriquer et monter l'horloge](../docs/montage.md#programmer-et-essayer-la-carte).

| Où | Quoi |
|---|---|
| [`components/core`](components/core) | ce que l'horloge affiche et comprend : phrases, animations, boutons, réglages, protocole. Rien n'y dépend de l'ESP32 |
| [`components/board`](components/board) | la carte : LED, boutons, capteurs, Wi-Fi ; une seconde version la remplace dans l'émulateur |
| [`main`](main) | l'ensemble : heure, Bluetooth, Internet, mémoire |
| [`web`](web) | `components/core` compilé en WebAssembly, pour l'aperçu de l'[application](../app) et la page du projet |
| [`exports`](exports) | les fichiers à écrire dans la carte |

## Construire et essayer

`python tools/maj.py` fait tout. Séparément :

| Commande | Effet |
|---|---|
| `python firmware/tools/construire.py` | construit dans l'image Docker d'Espressif et remplit `exports` |
| `python firmware/tools/construire.py --essai` | lance le programme dans un ESP32-S3 émulé (QEMU) et lui présente un téléphone virtuel et des réseaux Wi-Fi |
| `uv run --no-project --with playwright --with websockets python firmware/tests/application.py` | conduit l'application dans Chrome, reliée à la même horloge émulée |
| `uv run --no-project --with ziglang==0.17.1 python firmware/tools/essais.py` | essaie `components/core` sur l'ordinateur, en quelques secondes |

Le programme livré contient ESP-IDF, sous licence Apache 2.0, et les logiciels libres que cite
[sa page de licences](https://docs.espressif.com/projects/esp-idf/en/v5.5.7/esp32s3/COPYRIGHT.html).

Sous Windows, le Docker de WSL convient. L'émulateur ne vérifie ni la radio, ni les LED, ni les mesures : sur la première
horloge, contrôler les teintes (matrice de `output.cpp`), le courant réel, la portée derrière la façade et la luminosité
automatique.

## Ajouter une langue

1. Copier un fichier de [`common/langues`](../common/langues) et y écrire la grille et les phrases. La commande
   `python firmware/tools/gen_tables.py --lire de` montre les 288 phrases de l'allemand, lettre par lettre.
2. Dessiner dans [`mech/assets/lettres.svg`](../mech/assets/lettres.svg) les accents qui n'y sont pas.
3. Lancer `python tools/maj.py`. La façade se compose toute seule ; la langue apparaît dans l'application et dans le menu
   des boutons.

## Brochage

| Fonction | Broche | Remarque |
|---|---|---|
| Données des 114 LED | IO1 | SPI et DMA à 6,15 MHz : un octet du bus fait un bit de SKC6812RGBW. Sortie en faible courant, la piste fait 50 cm jusqu'au tampon 74AHCT1G125 |
| Retour de fin de chaîne | IO40 | l'image porte une LED de trop, dont les 32 bits doivent ressortir ici |
| Rail 5 V des LED | IO8 | TPS22965, actif à l'état haut ; 10 ms avant tout signal sur IO1 |
| Boutons ☼ / 1 / 5 / 60 | IO6 / IO5 / IO4 / IO2 | actifs à l'état bas, tirage 10 kΩ + 100 nF |
| I2C SDA / SCL | IO47 / IO48 | RV-3032-C7 (0x51), VEML7700 (0x10), tirages 4,7 kΩ |
| Interruption de l'horloge temps réel | IO21 | inutilisée |
| Mesure CC1 / CC2 | IO9 / IO10 | annonce du chargeur : 0,41 V = USB par défaut, 0,92 V = 1,5 A, 1,68 V = 3 A |
| Mesure +5 V | IO7 | pont 100 kΩ / 100 kΩ |
| LED d'état | IO38 | active à l'état haut, un éclat par seconde |
| USB D− / D+ | IO19 / IO20 | USB-Serial-JTAG : écriture et console |
| BOOT / RESET | IO0 / EN | poussoirs sur la carte |

## Règles

- **Teintes.** La LED blanche donne tout ce qu'elle peut ; le rouge, le vert et le bleu corrigent sa teinte.
- **Courant.** Les LED prennent au plus 330, 1200 ou 2400 mA selon l'annonce du chargeur, et moins si le +5 V fléchit.
  Quand la limite est atteinte, l'animation s'assombrit avant l'heure.
- **Heure.** Internet, à défaut le téléphone, à défaut les boutons. La puce RV-3032 la garde pendant les coupures.
- **Météo.** Un relevé d'[Open-Meteo](https://open-meteo.com/) tous les quarts d'heure, si un lieu est choisi et si les
  animations ne sont pas arrêtées. Service gratuit pour un usage non commercial, données sous licence CC BY 4.0. Un
  relevé de plus de trois heures n'est plus montré.
- **Éclairs.** Deux flashs au plus par éclair et près de quatre secondes entre deux éclairs, pour les personnes
  photosensibles.
- **Secrets.** Le mot de passe du Wi-Fi reste en clair dans la mémoire de l'ESP32. Le Bluetooth ne le relit jamais.

## Protocole Bluetooth

Service `56060f40-29e1-4b59-b899-4340dd451354`, valeurs `56060f41-…` à `56060f44-…`. Toutes demandent une liaison appairée
par code. Une ligne refusée fait refuser l'écriture entière.

| Valeur | Accès | Contenu |
|---|---|---|
| `…41` réglages | lire, écrire | une ligne `clé=valeur` par réglage ; on peut n'écrire que ce qui change |
| `…42` état | lire, s'abonner | heure, Wi-Fi, météo, mesures. La notification donne le nom de ce qu'il faut relire : `settings`, `state` ou `networks` |
| `…43` ordre | écrire | voir plus bas |
| `…44` réseaux | lire | une ligne `dBm,protégé,nom` par réseau Wi-Fi |

| Réglage | Valeurs |
|---|---|
| `name`, `lang` | nom de l'horloge (24 octets), code de la langue |
| `intro` | « IL EST » : `always`, ou `halves` pour les heures pleines et les demies |
| `color` | couleur sRGB, six chiffres hexadécimaux ; `fff3e2` n'allume que la LED blanche |
| `bright` | luminosité de 1 à 100, ou 0 pour automatique |
| `low`, `high`, `day` | en automatique : luminosité dans le noir et en plein jour, lumière du plein jour en lux |
| `show`, `level` | animations `off`, `brief` ou `always`, et leur intensité de 10 à 100 |
| `night`, `from`, `to` | heures calmes `same`, `calm` ou `off`, de et à, en minutes depuis minuit |
| `lat`, `lon`, `place` | lieu de la météo et son nom (40 octets) ; `0`, `0` = aucun |
| `zone`, `tz` | fuseau : son nom, et sa règle au format POSIX |

| Ordre | Effet |
|---|---|
| `time=1798108205000` | met à l'heure, en millisecondes depuis 1970, si Internet ne le fait pas |
| `try=storm,80,30,0,0,20` | joue une animation : ciel, force, vent, nuit, verglas, secondes. Ciels : `clear`, `scattered`, `clouds`, `fog`, `rain`, `snow`, `storm` |
| `scan=1` | cherche les réseaux Wi-Fi |
| `wifi=nom` et `pass=secret` | rejoint un réseau |
| `test=leds` | rouge, vert, bleu puis blanc sur toutes les LED |
| `forget=wifi`, `phones` ou `all` | oublie le réseau, les téléphones, ou tout |

Les téléphones gardent la table des valeurs en mémoire : ajouter à la fin, ne rien déplacer.
