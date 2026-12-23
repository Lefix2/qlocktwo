# Firmware (à faire)

Cible : ESP32-S3-MINI-1-N8 (Wi-Fi + Bluetooth LE, USB natif). Le framework
(ESP-IDF, Arduino/PlatformIO, ESPHome…) reste à choisir.

Ce que le matériel fixe déjà :

| Fonction | Broche | Remarque |
|---|---|---|
| Données LED (WS2812B, 114 LED) | IO1 | tampon 74AHCT1G125 côté carte, 800 kHz |
| Retour de fin de chaîne | IO40 | lit la sortie de la dernière LED (autotest) |
| Rail 5 V des LED | IO8 | TPS22965, actif à l'état haut, tirage bas : LED éteintes au démarrage |
| Boutons ☼ / 1 / 5 / 60 | IO6 / IO5 / IO4 / IO2 | actifs à l'état bas, tirage 10 kΩ + 100 nF |
| I2C SDA / SCL | IO47 / IO48 | RV-3032-C7 (0x51), VEML7700 (0x10), tirages 4,7 kΩ |
| Interruption RTC | IO21 | drain ouvert : activer le tirage interne |
| Mesure CC1 / CC2 | IO9 / IO10 | ADC1 : 0,41 V = USB par défaut, 0,92 V = 1,5 A, 1,68 V = 3 A |
| Mesure +5 V | IO7 | ADC1, pont 100 kΩ / 100 kΩ |
| LED d'état | IO38 | active à l'état haut |
| USB D− / D+ | IO19 / IO20 | USB-Serial-JTAG : flash et console sans adaptateur |
| BOOT / RESET | IO0 / EN | poussoirs sur la carte, atteints au trombone par deux trous d'épingle du fond |

`tools/gen_ledmap.py` génère `generated/ledmap.h` et `ledmap.json` depuis
`common/design.toml` : index de LED de chaque lettre (chaîne en serpentin),
LED des minutes et position des mots de la grille française.

Points d'attention pour le code :

- limiter le courant des LED selon ce que la source annonce sur CC1/CC2 (et
  réduire la luminosité si le +5 V s'effondre) ;
- ne piloter IO1 qu'une fois le rail LED établi (IO8 à 1, puis ~10 ms) ;
- sortie IO1 en faible courant de sortie : la piste fait 50 cm jusqu'au tampon.
