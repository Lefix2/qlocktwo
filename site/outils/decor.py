"""Decor du site : lumiere et arriere-plan flou, tires d'une photo a 360 degres d'un vrai salon.

    uv run --no-project --with opencv-python-headless --with numpy python site/outils/decor.py

A relancer seulement pour changer de decor (photo dans salon.py) : le resultat ne depend pas de
l'horloge. Ecrit dans site/src/assets/ :

  salon.hdr    lumiere de la piece (512 x 256), tournee dans le repere de la scene
  salon.webp   bande panoramique floutee par un diaphragme rond, dans l'espace lineaire : les
               fenetres debordent et s'arrondissent comme dans une photo a grande ouverture
"""
import pathlib

import cv2
import numpy as np
from salon import photo

OUT = pathlib.Path(__file__).resolve().parents[1] / "src" / "assets"

# La bande couvre ces lacets (degres) et ces tangentes de hauteur ; scene.js relit les memes valeurs.
YAW0, YAW1, TAN = -50.0, 200.0, 1.1
PX_PER_DEG, BLUR_DEG, EXPOSURE = 16, 1.8, 0.0
# Balance des blancs : ce pan de mur (lacet, tangente de hauteur) devient presque neutre.
WHITE_AT, WHITE = (-8.0, 0.12), (1.0, 0.985, 0.955)
# Lacet de la photo vu dans la direction du mur (-Z) : la piece visible derriere le mur est a droite.
YAW_AT_WALL = -13.0


def disc_blur(img: np.ndarray, r: float) -> np.ndarray:
    """Convolution par un disque plein de rayon ``r`` pixels (diaphragme ouvert)."""
    k = 2 * int(np.ceil(r)) + 3
    y, x = np.mgrid[:k, :k] - k // 2
    disc = np.clip(r + 0.5 - np.hypot(x, y), 0, 1).astype(np.float32)
    big = cv2.copyMakeBorder(img, k, k, k, k, cv2.BORDER_REPLICATE)
    kernel = np.zeros(big.shape[:2], np.float32)
    kernel[:k, :k] = disc / disc.sum()
    f = np.fft.rfft2(np.roll(kernel, (-(k // 2), -(k // 2)), (0, 1)))
    out = np.stack([np.fft.irfft2(np.fft.rfft2(big[..., c]) * f, s=kernel.shape) for c in range(3)], -1)
    return np.maximum(out[k:-k, k:-k], 0).astype(np.float32)


def develop(x: np.ndarray, ev: float) -> np.ndarray:
    """Exposition puis courbe filmique, vers du sRGB 8 bits."""
    x = x * 0.6 * 2.0**ev
    y = np.clip(x * (2.51 * x + 0.03) / (x * (2.43 * x + 0.59) + 0.14), 0, 1)
    return (np.where(y <= 0.0031308, 12.92 * y, 1.055 * y ** (1 / 2.4) - 0.055) * 255 + 0.5).astype(np.uint8)


def main():
    env = cv2.imread(str(photo()), cv2.IMREAD_ANYDEPTH | cv2.IMREAD_COLOR).astype(np.float32)
    h, w = env.shape[:2]
    cx, cy = int((WHITE_AT[0] / 360 + 0.5) * w), int((0.5 - np.arctan(WHITE_AT[1]) / np.pi) * h)
    ref = env[cy - 60:cy + 60, cx - 60:cx + 60].mean((0, 1))
    env *= np.float32(WHITE[::-1]) / ref * ref.mean()
    OUT.mkdir(parents=True, exist_ok=True)

    # lumiere : glTF/three.js place la direction -Z au quart de l'image
    light = cv2.resize(env, (512, 256), interpolation=cv2.INTER_AREA)
    light = np.roll(light, round(-(YAW_AT_WALL / 360 + 0.25) * 512), axis=1)
    cv2.imwrite(str(OUT / "salon.hdr"), light)

    # bande cylindrique : les verticales restent droites
    cols, rows = int((YAW1 - YAW0) * PX_PER_DEG), int(2 * TAN * np.degrees(1) * PX_PER_DEG)
    yaw, tan = np.meshgrid(np.linspace(YAW0, YAW1, cols), np.linspace(TAN, -TAN, rows))
    u, v = (yaw / 360 + 0.5) * w, (0.5 - np.arctan(tan) / np.pi) * h
    strip = cv2.remap(env, (u % w).astype(np.float32), v.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
    strip = disc_blur(np.minimum(strip, 120), BLUR_DEG * PX_PER_DEG)
    img = develop(cv2.resize(strip, (2560, round(rows * 2560 / cols)), interpolation=cv2.INTER_AREA), EXPOSURE)
    cv2.imwrite(str(OUT / "salon.webp"), img, [cv2.IMWRITE_WEBP_QUALITY, 86])
    for f in ("salon.hdr", "salon.webp"):
        print(f"{f} : {(OUT / f).stat().st_size / 1024:.0f} kio")
    print("bande", img.shape[1], "x", img.shape[0])


if __name__ == "__main__":
    main()
