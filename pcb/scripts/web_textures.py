"""Textures de la carte pour le site : vernis, cuivre, etamage et serigraphie, pris dans le fichier KiCad.

    uv run --no-project --with resvg-py --with numpy --with pillow python pcb/scripts/web_textures.py

Lit pcb/main/qlocktwo_main.kicad_pcb avec kicad-cli, sans rien y modifier, et ecrit
site/src/assets/carte_face.webp et carte_dos.webp (la carte seule, vue de face et vue de dos).
"""
import io
import pathlib
import shutil
import subprocess
import tempfile

import numpy as np
import resvg_py
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parents[2]
KICAD_CLI = shutil.which("kicad-cli") or r"C:\Program Files\KiCad\10.0\bin\kicad-cli.exe"
BOARD = ROOT / "pcb" / "main" / "qlocktwo_main.kicad_pcb"
OUT = ROOT / "site" / "src" / "assets"
SIZE, OVER = 2048, 2                                    # cote de la texture, surechantillonnage

MASK_BARE, MASK_COPPER = (0.012, 0.060, 0.030), (0.020, 0.105, 0.052)      # vernis vert, sans et avec cuivre (lineaire)
SILK, TIN = (0.72, 0.74, 0.70), (0.55, 0.55, 0.53)


def layer(tmp: pathlib.Path, name: str, mirror: bool) -> np.ndarray:
    """Couverture (0 a 1) d'une couche, cadree sur la carte."""
    svg = tmp / f"{name}.svg"
    subprocess.run([KICAD_CLI, "pcb", "export", "svg", "--output", str(svg), "--layers", name, "--mode-single", "--page-size-mode", "2",
                    "--exclude-drawing-sheet", "--black-and-white", "--drill-shape-opt", "0", *(["--mirror"] if mirror else []), str(BOARD)],
                   check=True, capture_output=True)
    png = resvg_py.svg_to_bytes(svg_path=str(svg), width=SIZE * OVER, height=SIZE * OVER, dpi=96, background="white")
    img = Image.open(io.BytesIO(bytes(png))).convert("L")
    return 1 - np.asarray(img, np.float32) / 255


def paint(tmp: pathlib.Path, side: str) -> Image.Image:
    cu, mask, silk = (layer(tmp, f"{side}.{n}", side == "B") for n in ("Cu", "Mask", "Silkscreen"))
    mix = lambda a, b, k: a + (np.asarray(b, np.float32) - a) * k[..., None]
    img = np.broadcast_to(np.asarray(MASK_BARE, np.float32), (*cu.shape, 3))
    img = mix(img, MASK_COPPER, cu)
    img = mix(img, SILK, silk * (1 - mask))
    img = mix(img, TIN, mask * cu)
    h, w = img.shape[0] // OVER, img.shape[1] // OVER
    img = img[: h * OVER, : w * OVER].reshape(h, OVER, w, OVER, 3).mean((1, 3))
    img = np.where(img <= 0.0031308, 12.92 * img, 1.055 * np.maximum(img, 1e-6) ** (1 / 2.4) - 0.055)
    return Image.fromarray((np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as t:
        for side, name in (("F", "carte_face"), ("B", "carte_dos")):
            img = paint(pathlib.Path(t), side)
            img.save(OUT / f"{name}.webp", quality=80, method=6)
            print(f"{name}.webp : {img.width} x {img.height}, {(OUT / f'{name}.webp').stat().st_size / 1024:.0f} kio")


if __name__ == "__main__":
    main()
