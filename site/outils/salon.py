"""Photos a 360 degres de Poly Haven (licence CC0), gardees dans le dossier temporaire :

  brown_photostudio_04   salon du site, Sergej Majboroda (https://polyhaven.com/a/brown_photostudio_04)
  reading_room           lumiere de la photo de la carte (https://polyhaven.com/a/reading_room)
"""
import pathlib
import tempfile
import urllib.request

URL = "https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/8k/{}_8k.hdr"


def photo(name: str) -> pathlib.Path:
    path = pathlib.Path(tempfile.gettempdir()) / f"{name}_8k.hdr"
    if not path.exists():
        print(f"telechargement de {name} (100 Mo)...")
        part = path.with_suffix(".part")
        with urllib.request.urlopen(urllib.request.Request(URL.format(name), headers={"User-Agent": "asset-fetch/1.0"})) as r, open(part, "wb") as fh:
            while chunk := r.read(1 << 20):
                fh.write(chunk)
        part.replace(path)
    return path
