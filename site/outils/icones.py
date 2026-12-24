"""Dessine les icones de l'application : app/icone-192.png et app/icone-512.png, le motif de site/src/favicon.svg.

    uv run --no-project --with pillow python site/outils/icones.py

Le motif tient dans le cercle central, seule partie que tous les telephones montrent.
"""
import pathlib

from PIL import Image, ImageDraw

ROOT = pathlib.Path(__file__).resolve().parents[2]
LIT = {(1, 0), (2, 0), (2, 1), (1, 2), (2, 2)}              # colonne, rangee
FINE = 4                                                    # dessin quatre fois plus grand, puis reduit

for size in (192, 512):
    u = size * FINE / 32
    image = Image.new("RGB", (size * FINE,) * 2, "#0b0b0b")
    draw = ImageDraw.Draw(image)
    for col in range(3):
        for row in range(3):
            x, y, r = (10 + 6 * col) * u, (10 + 6 * row) * u, (1.95 if (col, row) in LIT else 1.5) * u
            draw.ellipse((x - r, y - r, x + r, y + r), fill="#ffffff" if (col, row) in LIT else "#5a5956")
    image.resize((size, size), Image.LANCZOS).save(ROOT / "app" / f"icone-{size}.png", optimize=True)
